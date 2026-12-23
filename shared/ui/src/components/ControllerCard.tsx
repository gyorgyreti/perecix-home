import ScienceOutlined from '@mui/icons-material/ScienceOutlined';
import { Box, Button, Card, Chip, Collapse, IconButton, Stack, Tooltip, Typography } from '@mui/material';
import AddLinkOutlined from '@mui/icons-material/AddLinkOutlined';
import ExpandMore from '@mui/icons-material/ExpandMore';
import InstallDesktopOutlined from '@mui/icons-material/InstallDesktopOutlined';
import OpenInFull from '@mui/icons-material/OpenInFull';
import { Children, useId, useState, type ReactNode } from 'react';
import { useMessages } from '../i18n';
import { platformMessages } from '../messages';
import { widgetGridSx } from '../widgets/DeviceWidget';
import { ItemMenu } from './ItemMenu';

export interface ControllerCardProps {
  title: string;
  controllerId: string;
  online: boolean;
  /** Marks the controller running on the central (the one reachable from outside). */
  central?: boolean;
  /** Layout editing: a drag handle shown before the title. */
  dragHandle?: ReactNode;
  children: ReactNode;
  /** Opens the controller's full view (icon and menu item, like on device widgets). */
  onOpen?: () => void;
  /** Rename and delete are offered only when given (e.g. not to a user without admin rights). */
  onRename?: () => void;
  onDelete?: () => void;
  /** Admins: connect a new device (an icon in the header; a button in the middle while there is none). */
  onAddDevice?: () => void;
  /** Admins: a paired machine that never reported in yet: install it (instead of the offline note). */
  onInstall?: () => void;
  /** A simulated controller (DEV): a flask by its name (instead of "(mock)" in it). */
  simulated?: boolean;
  /** How many of its devices are hidden (the "hide simulated devices" switch): said instead of "no devices yet". */
  hiddenCount?: number;
}

/** One location (controller) with its device widgets in a fixed-cell grid. */
export function ControllerCard({ title, controllerId, online, central, dragHandle, children, onOpen, onRename, onDelete, onAddDevice, onInstall, simulated, hiddenCount = 0 }: ControllerCardProps) {
  const t = useMessages(platformMessages);
  const headingId = useId();
  const deviceCount = Children.count(children);
  // Offline controllers are shown compact; their devices (last known state) on request.
  const [expanded, setExpanded] = useState(false);
  // An online location can be folded up to its header (remembered in this browser, by controller).
  const [folded, setFoldedState] = useState(() => {
    try { return window.localStorage.getItem(`gh.folded.${controllerId}`) === '1'; } catch { return false; }
  });
  const setFolded = (value: boolean) => {
    setFoldedState(value);
    try { window.localStorage.setItem(`gh.folded.${controllerId}`, value ? '1' : '0'); } catch { /* private window */ }
  };
  const canFold = online && !dragHandle && deviceCount > 0;
  const showDevices = (online && !(canFold && folded)) || expanded || !!dragHandle;

  return (
    <Card component="section" aria-labelledby={headingId}
      sx={{ p: { xs: 1.5, sm: 2 }, mb: 2, bgcolor: online ? 'background.paper' : 'transparent', borderStyle: online ? 'solid' : 'dashed' }}>
      <Stack direction="row" alignItems="center" spacing={1} mb={showDevices && deviceCount ? 1.5 : 0}>
        {dragHandle}
        <Tooltip title={t('controllerId', { id: controllerId })} placement="top-start" describeChild>
          {/* Its name as given, for screen readers too; a simulated one shows it without "(mock)", with a flask. */}
          <Typography id={headingId} variant="h6" component="h2" noWrap sx={{ minWidth: 0 }} aria-label={title}>
            {simulated ? title.replace(/\s*\(mock\)\s*$/i, '') : title}
          </Typography>
        </Tooltip>
        {simulated && (
          <Tooltip title={t('simulatedController')}>
            <ScienceOutlined role="img" aria-label={t('simulatedController')} data-simulated="true" sx={{ fontSize: 20, color: 'info.main' }} />
          </Tooltip>
        )}
        {/* Only reachability in the header: green or grey. */}
        <Tooltip title={online ? t('online') : t('offline')}>
          <Box role="img" aria-label={online ? t('online') : t('offline')}
            sx={{ width: 10, height: 10, borderRadius: '50%', flexShrink: 0, bgcolor: online ? 'success.main' : 'text.disabled' }} />
        </Tooltip>
        {central && (
          <Tooltip title={t('centralHint')}>
            <Chip size="small" color="primary" variant="outlined" label={t('centralKind')} sx={{ flexShrink: 0 }} />
          </Tooltip>
        )}
        <Box sx={{ flex: 1 }} />
        {!online && !dragHandle && deviceCount > 0 && (
          <Button size="small" color="inherit" onClick={() => setExpanded(value => !value)}
            endIcon={<ExpandMore sx={{ transform: expanded ? 'rotate(180deg)' : 'none', transition: 'transform 200ms' }} />}>
            {t('deviceCount', { count: deviceCount, s: deviceCount === 1 ? '' : 's' })}
          </Button>
        )}
        {canFold && (
          // Folded: its device count instead of its tiles; a click (here or on the count) unfolds it.
          <Button size="small" color="inherit" onClick={() => setFolded(!folded)} aria-expanded={!folded} data-testid="fold-location"
            aria-label={folded ? t('unfoldLocation', { name: title }) : t('foldLocation', { name: title })}
            endIcon={<ExpandMore sx={{ transform: folded ? 'none' : 'rotate(180deg)', transition: 'transform 200ms' }} />}
            sx={{ color: 'text.secondary', minWidth: 0 }}>
            {folded ? t('deviceCount', { count: deviceCount, s: deviceCount === 1 ? '' : 's' }) : null}
          </Button>
        )}
        {!dragHandle && onAddDevice && online && deviceCount > 0 && (
          <Tooltip title={t('addDevice')}>
            <IconButton size="small" aria-label={t('addDeviceTo', { name: title })} onClick={onAddDevice}>
              <AddLinkOutlined fontSize="small" />
            </IconButton>
          </Tooltip>
        )}
        {!dragHandle && onOpen && (
          <Tooltip title={t('fullView')}>
            <IconButton size="small" aria-label={t('openFullView', { name: title })} onClick={onOpen}>
              <OpenInFull sx={{ fontSize: 16 }} />
            </IconButton>
          </Tooltip>
        )}
        {!dragHandle && <ItemMenu name={title} onOpen={onOpen} onEdit={onRename} onDelete={onDelete} />}
      </Stack>
      {!online && onInstall && !dragHandle ? (
        // Nothing to see before the machine is installed: the next step instead.
        <Stack alignItems="center" spacing={1} sx={{ py: 2.5, textAlign: 'center' }}>
          <Typography color="text.secondary">{t('notInstalled')}</Typography>
          <Button variant="contained" startIcon={<InstallDesktopOutlined />} onClick={onInstall}>{t('install')}</Button>
        </Stack>
      ) : !online && (
        <Typography variant="body2" color="text.secondary" mt={0.5}>{t('controllerOffline')}</Typography>
      )}
      {deviceCount === 0 && hiddenCount > 0 && (
        <Typography variant="body2" color="text.secondary" sx={{ pt: 0.5 }}>{t('simulatedHidden', { n: hiddenCount })}</Typography>
      )}
      {deviceCount === 0 && hiddenCount === 0 && online && !dragHandle && onAddDevice && (
        // The same icon as in the header later on, so it is learnt here.
        // One compact line: an empty controller takes little room (its hint on hover).
        <Stack direction="row" alignItems="center" justifyContent="space-between" spacing={2} flexWrap="wrap" useFlexGap
          sx={{ pt: 0.5 }}>
          <Typography variant="body2" color="text.secondary" title={t('addDeviceHint')}>{t('noDevicesYet')}</Typography>
          <Button size="small" variant="outlined" startIcon={<AddLinkOutlined />} onClick={onAddDevice}>{t('addDevice')}</Button>
        </Stack>
      )}
      {deviceCount > 0 && (
        <Collapse in={showDevices} unmountOnExit>
          <Box sx={{ ...widgetGridSx, mt: online ? 0 : 1.5 }}>{children}</Box>
        </Collapse>
      )}
    </Card>
  );
}
