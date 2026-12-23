import { Badge, Box, Button, Divider, IconButton, List, ListItemButton, ListItemIcon, ListItemText, Popover, Stack, Tooltip, Typography } from '@mui/material';
import AdminPanelSettingsOutlined from '@mui/icons-material/AdminPanelSettingsOutlined';
import CheckCircleOutline from '@mui/icons-material/CheckCircleOutline';
import HighlightOff from '@mui/icons-material/HighlightOff';
import KeyOutlined from '@mui/icons-material/KeyOutlined';
import NotificationsOutlined from '@mui/icons-material/NotificationsOutlined';
import PersonAddAlt1Outlined from '@mui/icons-material/PersonAddAlt1Outlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import NotificationsActiveOutlined from '@mui/icons-material/NotificationsActiveOutlined';
import { useState, type ReactElement } from 'react';
import type { AppNotification } from '@george-home/shared-ui';
import { useAccountText } from './accountUi';

const ICONS: Record<string, ReactElement> = {
  automation: <NotificationsActiveOutlined fontSize="small" color="warning" />,
  user_registered: <PersonAddAlt1Outlined fontSize="small" color="primary" />,
  access_requested: <KeyOutlined fontSize="small" color="warning" />,
  access_approved: <CheckCircleOutline fontSize="small" color="success" />,
  access_rejected: <HighlightOff fontSize="small" color="error" />,
  access_changed: <TuneOutlined fontSize="small" color="primary" />,
  role_changed: <AdminPanelSettingsOutlined fontSize="small" color="primary" />,
};

/** Where a notification leads when opened. */
export function notificationTarget(entry: AppNotification): string | undefined {
  switch (entry.kind) {
    case 'user_registered': return entry.data.user_id ? `#/admin/felhasznalok/${encodeURIComponent(entry.data.user_id)}` : '#/admin/felhasznalok';
    case 'access_requested': return '#/admin';
    case 'access_rejected': return '#/beallitasok';
    case 'role_changed': return entry.data.role === 'admin' ? '#/admin' : '';
    case 'access_approved':
    case 'automation':
    case 'access_changed': return '';
    default: return undefined;
  }
}

interface NotificationBellProps {
  notifications: { unread: number; items: AppNotification[] };
  onRead: (ids: string[] | 'all') => void;
  onNavigate: (hash: string) => void;
}

/** In-app notifications: unread count on the bell, the latest ones in a list. */
export function NotificationBell({ notifications, onRead, onNavigate }: NotificationBellProps) {
  const { t, notification, ago } = useAccountText();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const label = t('notificationsLabel', { count: notifications.unread });

  // The same notification many times in a row (an alert of an automation) is one row: "×12".
  const groups: { entry: AppNotification; ids: string[]; unread: number }[] = [];
  for (const entry of notifications.items) {
    const text = notification(entry);
    const last = groups[groups.length - 1];
    if (last && last.entry.kind === entry.kind && notification(last.entry).title === text.title && notification(last.entry).body === text.body) {
      last.ids.push(entry.id);
      if (!entry.read) last.unread += 1;
    } else {
      groups.push({ entry, ids: [entry.id], unread: entry.read ? 0 : 1 });
    }
  }

  const open = (entry: AppNotification, ids: string[] = [entry.id], unread = entry.read ? 0 : 1) => {
    setAnchor(null);
    if (unread) onRead(ids);
    const target = notificationTarget(entry);
    if (target !== undefined) onNavigate(target);
  };

  return (
    <>
      <Tooltip title={t('notificationsTitle')}>
        <IconButton aria-label={label} onClick={event => setAnchor(event.currentTarget)}>
          {/* Up to "9+": a big number every day says nothing more than "a few". */}
          <Badge badgeContent={notifications.unread} color="error" max={9}>
            <NotificationsOutlined />
          </Badge>
        </IconButton>
      </Tooltip>
      <Popover open={!!anchor} anchorEl={anchor} onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        slotProps={{ paper: { sx: { width: 380, maxWidth: 'calc(100vw - 32px)' } } }}>
        <Stack direction="row" alignItems="center" sx={{ px: 2, py: 1.25 }}>
          <Typography variant="subtitle1" component="h2" fontWeight={650} sx={{ flex: 1 }}>{t('notificationsTitle')}</Typography>
          <Button size="small" disabled={notifications.unread === 0} onClick={() => onRead('all')}>{t('markAllRead')}</Button>
        </Stack>
        <Divider />
        {notifications.items.length === 0 ? (
          <Typography color="text.secondary" sx={{ p: 2 }}>{t('noNotifications')}</Typography>
        ) : (
          <List dense disablePadding aria-label={t('notificationsTitle')} sx={{ maxHeight: 420, overflowY: 'auto' }}>
            {groups.map(({ entry, ids, unread }) => {
              const text = notification(entry);
              return (
                <ListItemButton key={entry.id} onClick={() => open(entry, ids, unread)} alignItems="flex-start"
                  sx={{ py: 1, bgcolor: unread ? 'action.hover' : undefined }}>
                  <ListItemIcon sx={{ minWidth: 36, mt: 0.5 }}>{ICONS[entry.kind] ?? <NotificationsOutlined fontSize="small" />}</ListItemIcon>
                  <ListItemText
                    primary={<Box component="span" sx={{ fontWeight: unread ? 650 : 400 }}>{text.title}
                      {ids.length > 1 && <Box component="span" sx={{ ml: 0.75, color: 'text.secondary', fontWeight: 400 }}>×{ids.length}</Box>}</Box>}
                    secondary={<>{text.body && <Box component="span" sx={{ display: 'block' }}>{text.body}</Box>}
                      {entry.kind === 'automation' && entry.data.camera_target && entry.data.camera_device_id && entry.data.camera_picture && (
                        <Box component="img" data-testid="notification-picture" alt={t('notificationPicture')} loading="lazy"
                          src={`/api/camera/event?${new URLSearchParams({ target: entry.data.camera_target,
                            device_id: entry.data.camera_device_id, id: entry.data.camera_picture })}`}
                          onError={event => { (event.currentTarget as HTMLImageElement).style.display = 'none'; }}
                          sx={{ display: 'block', width: '100%', maxHeight: 180, objectFit: 'cover', borderRadius: 1, my: 0.75 }} />
                      )}
                      {ago(entry.created_at)}</>} />
                  {unread > 0 && <Box aria-hidden sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: 'error.main', mt: 1, ml: 1, flexShrink: 0 }} />}
                </ListItemButton>
              );
            })}
          </List>
        )}
      </Popover>
    </>
  );
}
