import VisibilityOutlined from '@mui/icons-material/VisibilityOutlined';
import { Box, Card, CircularProgress, Divider, IconButton, ListItemIcon, ListItemText, ListSubheader, Menu, MenuItem, Tooltip, Typography } from '@mui/material';
import Check from '@mui/icons-material/Check';
import CloudOffOutlined from '@mui/icons-material/CloudOffOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import DragIndicator from '@mui/icons-material/DragIndicator';
import EditOutlined from '@mui/icons-material/EditOutlined';
import LocalOfferOutlined from '@mui/icons-material/LocalOfferOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import SwapHorizOutlined from '@mui/icons-material/SwapHorizOutlined';
import MoreVert from '@mui/icons-material/MoreVert';
import OpenInFull from '@mui/icons-material/OpenInFull';
import OpenWith from '@mui/icons-material/OpenWith';
import ScienceOutlined from '@mui/icons-material/ScienceOutlined';
import SettingsOutlined from '@mui/icons-material/SettingsOutlined';
import { keyframes } from '@mui/material/styles';
import { forwardRef, useState, type ReactNode } from 'react';
import { uiLocale, useLocalized, useMessages } from '../i18n';
import { platformMessages } from '../messages';
import type { WidgetSize } from '../types';
import { availableSizes, kindLabelOf, type AnyDeviceDefinition, type DeviceViewProps } from './definition';
import { describeDevice } from '../capabilities/legacyBridge';
import { properties, writable } from '../capabilities/model';
import { driverReportInterval } from '../capabilities/driverData';

/** Grid cells a widget occupies: small 1×1, medium 2×1, large 2×2. */
export const WIDGET_SPAN: Record<WidgetSize, { gridColumn: string; gridRow: string }> = {
  small: { gridColumn: 'span 1', gridRow: 'span 1' },
  medium: { gridColumn: 'span 2', gridRow: 'span 1' },
  large: { gridColumn: 'span 2', gridRow: 'span 2' },
};

const wiggle = keyframes`
  from { transform: rotate(-0.9deg); }
  to { transform: rotate(0.9deg); }
`;

/** A stable, per-widget timing, so the widgets do not wiggle in sync. */
function wigglePhase(name: string) {
  let hash = 0;
  for (const char of name) hash = (hash * 31 + char.charCodeAt(0)) | 0;
  hash = Math.abs(hash);
  return { duration: 180 + (hash % 60), delay: -(hash % 300) };
}

/** Fixed-cell grid for widgets: always 2 columns on phones, as many as fit above. */
export const widgetGridSx = {
  display: 'grid',
  gap: 1.5,
  gridTemplateColumns: { xs: 'repeat(2, minmax(0, 1fr))', sm: 'repeat(auto-fill, minmax(180px, 1fr))' },
  gridAutoRows: '136px',
  gridAutoFlow: 'row dense',
} as const;

/** A grid cell of the widget's size; the widget fills it. */
export const WidgetCell = forwardRef<HTMLDivElement, { size: WidgetSize; children: ReactNode; style?: React.CSSProperties }>(
  function WidgetCell({ size, children, style, ...rest }, ref) {
    return <Box ref={ref} style={style} sx={{ ...WIDGET_SPAN[size], minWidth: 0, minHeight: 0 }} {...rest}>{children}</Box>;
  });

/** Icon in a round badge, used by widgets and the full view. */
export function DeviceIcon({ children, active, live, size = 32 }: {
  children: ReactNode; active?: boolean; size?: number;
  /** A device that only measures (a sensor): it has no on/off, it works while it reports: a quiet green circle. */
  live?: boolean;
}) {
  return (
    <Box aria-hidden sx={theme => ({
      width: size, height: size, borderRadius: '50%', flexShrink: 0, display: 'grid', placeItems: 'center',
      bgcolor: active ? 'rgba(217, 130, 50, 0.16)' : live ? 'rgba(31, 122, 99, 0.18)' : 'action.hover',
      ...(active && theme.applyStyles('dark', { bgcolor: 'rgba(240, 163, 94, 0.18)' })),
      ...(live && !active && theme.applyStyles('dark', { bgcolor: 'rgba(110, 200, 170, 0.16)' })),
      transition: 'background-color 250ms',
      '& .MuiSvgIcon-root': { fontSize: size * 0.6 },
    })}>{children}</Box>
  );
}

export interface DeviceWidgetProps {
  definition: AnyDeviceDefinition;
  view: DeviceViewProps;
  name: string;
  size: WidgetSize;
  /** Layout editing: the widget is only a drag target, its controls are inactive. */
  editing?: boolean;
  onSizeChange: (size: WidgetSize) => void;
  onOpen: () => void;
  /** Opens the full view on its settings tab; the menu item shows if given. */
  onSettings?: () => void;
  /** Rename and delete are offered only when given. */
  onRename?: () => void;
  onDelete?: () => void;
  /** Admins, real devices: hand the device to another controller. */
  onHandOver?: () => void;
  /** Admins: the device's tags (and its channels' names). */
  onLabels?: () => void;
  /** On a Screen: no full-view button and no menu (its size is the Screen's tile, not the dashboard's). */
  bare?: boolean;
}

/**
 * The platform frame around a device package's widget: fills its grid cell,
 * header with icon (status badge on its corner), name, full-view button and
 * menu. Clicking the widget itself does nothing; only its controls act.
 */
export function DeviceWidget({ definition, view, name, size, editing = false, onSizeChange, onOpen, onSettings, onRename, onDelete, onHandOver, onLabels, bare = false }: DeviceWidgetProps) {
  const t = useMessages(platformMessages);
  const localized = useLocalized();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const Widget = definition.widgets[size] ?? definition.widgets[definition.defaultSize]!;
  const sizes = availableSizes(definition);
  // While editing the layout nothing looks "on": the widget is only something to move.
  const active = !editing && view.online && !!definition.isActive?.(view.device);
  // A device that only measures: "working" while it reports (green), and how fresh its last report is.
  const sensor = !editing && view.online && sensorOnly(view.device);
  const reportedAt = (view.device as { reported_at?: number }).reported_at;
  const fresh = sensor && typeof reportedAt === 'number'
    ? freshness(reportedAt, driverReportInterval(view.device.driver, (view.device as { product?: string }).product), t) : null;
  const phase = wigglePhase(name);
  const close = () => setAnchor(null);
  const sizeLabel = { small: t('sizeSmall'), medium: t('sizeMedium'), large: t('sizeLarge') };

  // The name opens the full view too (a bigger target than the small icon, on a phone above all).
  const nameText = (singleLine: boolean) => (
    <Typography fontWeight={650} title={name} noWrap={singleLine}
      onClick={editing || bare ? undefined : onOpen} data-testid="widget-name"
      sx={{
      flex: 1, minWidth: 0, fontSize: 14, ...(!editing && !bare && { cursor: 'pointer', '&:hover': { textDecoration: 'underline' } }),
      ...(!singleLine && { lineHeight: 1.2, overflow: 'hidden', overflowWrap: 'anywhere', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }),
    }}>{name}</Typography>
  );

  return (
    <Card role="group" aria-label={name}
      sx={theme => ({
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        p: 1.5,
        // Unreachable is not "off": a dashed border, the content in grey (an "off" device keeps its colours).
        opacity: view.online ? 1 : 0.85,
        ...(!view.online && !editing && {
          borderStyle: 'dashed',
          borderColor: theme.palette.text.disabled,
          '& .gh-widget-body': { filter: 'grayscale(1)', opacity: 0.6 },
        }),
        transition: 'background-color 250ms, border-color 250ms, opacity 400ms, box-shadow 200ms',
        // On: a quiet sign (a warm border and the icon's warm circle), not a coloured card: many at once stay calm.
        // A sensor that works (it reports): the same sign in green; an "off" device is the only one without.
        ...(sensor && !active && {
          borderColor: 'rgba(31, 122, 99, 0.45)',
          boxShadow: 'inset 0 0 0 1px rgba(31, 122, 99, 0.18)',
          ...theme.applyStyles('dark', { borderColor: 'rgba(110, 200, 170, 0.40)', boxShadow: 'inset 0 0 0 1px rgba(110, 200, 170, 0.16)' }),
        }),
        ...(active && {
          borderColor: 'rgba(217, 130, 50, 0.55)',
          boxShadow: 'inset 0 0 0 1px rgba(217, 130, 50, 0.25)',
          ...theme.applyStyles('dark', { borderColor: 'rgba(240, 163, 94, 0.45)', boxShadow: 'inset 0 0 0 1px rgba(240, 163, 94, 0.20)' }),
        }),
        ...(editing && {
          position: 'relative',
          cursor: 'grab',
          borderStyle: 'dashed',
          borderWidth: 2,
          borderColor: 'primary.main',
          opacity: 1,
          '&:active': { cursor: 'grabbing' },
          // Gentle wiggle, each widget in its own phase; none when the OS asks for reduced motion.
          animation: `${wiggle} ${phase.duration}ms ease-in-out ${phase.delay}ms infinite alternate`,
          '@media (prefers-reduced-motion: reduce)': { animation: 'none' },
        }),
      })}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, height: 32, flexShrink: 0 }}>
        {/* The status badge sits on the icon's corner, so it never shifts anything. */}
        <Box sx={{ position: 'relative', flexShrink: 0, mr: 0.5 }}>
          <DeviceIcon active={active} live={sensor}>{definition.icon(view.device, view.online)}</DeviceIcon>
          {(view.device as { simulated?: boolean }).simulated && (
            // A simulated device (a driver's mock): a small blue flask on the icon's other corner, on every tile size.
            <Tooltip title={t('simulatedDevice')}>
              <Box role="img" aria-label={t('simulatedDevice')} data-simulated="true"
                sx={{ position: 'absolute', left: -5, bottom: -5, width: 18, height: 18, borderRadius: '50%',
                  bgcolor: 'background.paper', display: 'grid', placeItems: 'center', boxShadow: 1 }}>
                <ScienceOutlined sx={{ fontSize: 12, color: 'info.main' }} />
              </Box>
            </Tooltip>
          )}
          {(!view.online || view.pending) && (
            <Box sx={{ position: 'absolute', right: -5, bottom: -5, width: 18, height: 18, borderRadius: '50%',
              bgcolor: 'background.paper', display: 'grid', placeItems: 'center', boxShadow: 1 }}>
              {!view.online
                ? <Tooltip title={t('offlineHint')}><CloudOffOutlined aria-label={t('offline')} sx={{ fontSize: 13, color: 'text.secondary' }} /></Tooltip>
                : <CircularProgress size={11} thickness={6} color="warning" aria-label={t('pending')} />}
            </Box>
          )}
        </Box>
        {/* Small widgets show the name on its own full-width line below. */}
        {size === 'small' ? <Box sx={{ flex: 1 }} /> : nameText(false)}
        {editing ? (
          <DragIndicator aria-hidden sx={{ color: 'text.secondary' }} />
        ) : bare ? null : (
          <>
            {fresh && (
              <Tooltip title={t(fresh.stale ? 'reportedStale' : 'reported', { ago: fresh.ago })}>
                <Box role="img" aria-label={t(fresh.stale ? 'reportedStale' : 'reported', { ago: fresh.ago })} data-fresh={fresh.stale ? 'stale' : 'fresh'}
                  sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5, mr: 0.25, flexShrink: 0 }}>
                  <Box sx={{ width: 7, height: 7, borderRadius: '50%', bgcolor: fresh.stale ? 'warning.main' : 'success.main' }} />
                  {size !== 'small' && <Typography variant="caption" color={fresh.stale ? 'warning.main' : 'text.secondary'} noWrap>{fresh.ago}</Typography>}
                </Box>
              </Tooltip>
            )}
            {!view.online && size !== 'small' && (
              // Said in words, not only by the grey: unreachable is a problem, "off" is not.
              <Typography variant="caption" color="text.secondary" noWrap sx={{ fontWeight: 600, mr: 0.25 }}>{t('unreachable')}</Typography>
            )}
            {view.device.protected && (
              <Tooltip title={t('protectedHint')}>
                <LockOutlined aria-label={t('protectedDevice')} sx={{ fontSize: 16, color: 'text.secondary', mx: 0.25 }} />
              </Tooltip>
            )}
            {view.readOnly && !view.device.protected && (
              <Tooltip title={t('viewOnlyHint')}>
                <VisibilityOutlined aria-label={t('viewOnly')} sx={{ fontSize: 16, color: 'text.secondary', mx: 0.25 }} />
              </Tooltip>
            )}
            <Tooltip title={t('fullView')}>
              <IconButton size="small" aria-label={t('openFullView', { name })} onClick={onOpen}>
                <OpenInFull sx={{ fontSize: 16 }} />
              </IconButton>
            </Tooltip>
            <IconButton size="small" aria-label={t('actions', { name })} onClick={event => setAnchor(event.currentTarget)} sx={{ mr: -0.75 }}>
              <MoreVert fontSize="small" />
            </IconButton>
          </>
        )}
        <Menu anchorEl={anchor} open={!!anchor} onClose={close}>
          <MenuItem onClick={() => { close(); onOpen(); }}>
            <ListItemIcon><OpenInFull fontSize="small" /></ListItemIcon>{t('fullView')}
          </MenuItem>
          {onSettings && (
            <MenuItem onClick={() => { close(); onSettings(); }}>
              <ListItemIcon><SettingsOutlined fontSize="small" /></ListItemIcon>{t('deviceSettings')}
            </MenuItem>
          )}
          {sizes.length > 1 && [
            <Divider key="d1" />,
            <ListSubheader key="h" sx={{ lineHeight: '32px', bgcolor: 'transparent' }}>{t('size')}</ListSubheader>,
            ...sizes.map(option => (
              <MenuItem key={option} selected={option === size} onClick={() => { close(); if (option !== size) onSizeChange(option); }}>
                <ListItemIcon>{option === size && <Check fontSize="small" />}</ListItemIcon>
                <ListItemText secondary={option === definition.defaultSize ? t('default') : undefined}>{sizeLabel[option]}</ListItemText>
              </MenuItem>
            )),
          ]}
          {(onRename || onLabels || onHandOver || onDelete) && <Divider />}
          {onRename && (
            <MenuItem onClick={() => { close(); onRename(); }}>
              <ListItemIcon><EditOutlined fontSize="small" /></ListItemIcon>{t('rename')}
            </MenuItem>
          )}
          {onLabels && (
            <MenuItem onClick={() => { close(); onLabels(); }}>
              <ListItemIcon><LocalOfferOutlined fontSize="small" /></ListItemIcon>{t('labels')}
            </MenuItem>
          )}
          {onHandOver && (
            <MenuItem onClick={() => { close(); onHandOver(); }}>
              <ListItemIcon><SwapHorizOutlined fontSize="small" /></ListItemIcon>{t('handOver')}
            </MenuItem>
          )}
          {onDelete && (
            <MenuItem onClick={() => { close(); onDelete(); }} sx={{ color: 'error.main' }}>
              <ListItemIcon><DeleteOutline fontSize="small" color="error" /></ListItemIcon>{t('delete')}
            </MenuItem>
          )}
        </Menu>
      </Box>
      {size === 'small' && !definition.nameOnPicture && <Box sx={{ mt: 0.75, display: 'flex', flexShrink: 0 }}>{nameText(true)}</Box>}
      <Box sx={{ position: 'relative', flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', mt: size === 'small' ? 0.25 : 1 }}>
        <Box className="gh-widget-body" title={editing ? undefined : localized(kindLabelOf(definition, view.device))} aria-hidden={editing || undefined}
          sx={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', overflow: 'hidden',
            // Controls are visibly out of order while editing: faded, grey and not interactive.
            ...(editing && { pointerEvents: 'none', userSelect: 'none', opacity: 0.3, filter: 'grayscale(1)' }) }}>
          {!view.online && !editing && view.device.kind !== 'tv' ? (
            // Unreachable: one line instead of controls that cannot work (a TV keeps its own: it can be woken).
            <Typography variant="body2" color="text.secondary" data-testid="unreachable-line" sx={{ pt: 0.25 }}>
              {lastSeenText(reportedAt, t, size !== 'small')}
            </Typography>
          ) : <Widget {...view} />}
        </Box>
        {size === 'small' && definition.nameOnPicture && (
          // A camera's small tile: its picture fills it, the name on its bottom edge.
          <Box sx={{ position: 'absolute', left: 6, right: 6, bottom: 6, display: 'flex', zIndex: 1, pointerEvents: 'none' }}>
            <Box sx={{ display: 'flex', minWidth: 0, maxWidth: '100%', px: 0.75, borderRadius: 1, bgcolor: 'rgba(0,0,0,0.55)',
              color: 'common.white', pointerEvents: 'auto' }}>{nameText(true)}</Box>
          </Box>
        )}
        {editing && (
          // "Move" sign over the (inactive) content; the name above stays readable.
          <Box aria-hidden sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', pointerEvents: 'none' }}>
            <Box sx={{ width: 36, height: 36, borderRadius: '50%', display: 'grid', placeItems: 'center',
              bgcolor: 'primary.main', color: 'primary.contrastText', boxShadow: 3 }}>
              <OpenWith fontSize="small" />
            </Box>
          </Box>
        )}
      </Box>
    </Card>
  );
}

/** Whether a device only measures (sensors, button events; nothing on it to switch or set). */
function sensorOnly(device: DeviceViewProps['device']) {
  if (device.kind === 'weather_station') return true;
  const main = describeDevice(device).channels.flatMap(channel => channel.capabilities)
    .filter(item => (item.category ?? 'main') === 'main');
  return main.length > 0 && main.every(item => item.type.startsWith('sensor') || item.type === 'event'
    || (['binary', 'number', 'enum', 'text'].includes(item.type) && !properties(item).some(spec => writable(spec))));
}

/** How long ago it last reported ("2 p", "3 ó"), and whether that is late (over three times its usual interval). */
function freshness(reportedAt: number, interval: number, t: (key: 'agoMinutes' | 'agoHours' | 'agoDays', values: { n: number }) => string) {
  const seconds = Math.max(0, Date.now() / 1000 - reportedAt);
  const ago = seconds < 3600 ? t('agoMinutes', { n: Math.max(1, Math.floor(seconds / 60)) })
    : seconds < 172800 ? t('agoHours', { n: Math.floor(seconds / 3600) }) : t('agoDays', { n: Math.floor(seconds / 86400) });
  return { ago, stale: seconds > interval * 3 };
}

/** "Nem elérhető · utoljára 10:42" (today; "dec. 1. 10:42" before), or just "Nem elérhető"; under a header that says it
 * already: "Utoljára: 10:42". */
function lastSeenText(reportedAt: number | undefined, t: (key: 'unreachable' | 'unreachableSince' | 'lastSeenAt' | 'neverSeen', values?: { when: string }) => string,
  headerSaysIt = false) {
  // A medium or large tile's header says "Nem elérhető" already: here only when it was last seen.
  if (typeof reportedAt !== 'number') return headerSaysIt ? t('neverSeen') : t('unreachable');
  const when = new Date(reportedAt * 1000);
  const today = new Date().toDateString() === when.toDateString();
  const text = today ? when.toLocaleTimeString(uiLocale(), { hour: '2-digit', minute: '2-digit' })
    : when.toLocaleString(uiLocale(), { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  return t(headerSaysIt ? 'lastSeenAt' : 'unreachableSince', { when: text });
}
