import { Divider, IconButton, ListItemIcon, Menu, MenuItem } from '@mui/material';
import CodeOutlined from '@mui/icons-material/CodeOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EditOutlined from '@mui/icons-material/EditOutlined';
import LocalOfferOutlined from '@mui/icons-material/LocalOfferOutlined';
import MoreVert from '@mui/icons-material/MoreVert';
import OpenInFull from '@mui/icons-material/OpenInFull';
import SwapHorizOutlined from '@mui/icons-material/SwapHorizOutlined';
import { useState } from 'react';
import { useMessages } from '../i18n';
import { platformMessages } from '../messages';

/** Full view / rename / hand over / delete menu of a location or device (and a device's API page); nothing when none
 * is offered. */
export function ItemMenu({ name, onOpen, onEdit, onLabels, onHandOver, onDelete, onApi }: {
  name: string; onOpen?: () => void; onEdit?: () => void; onLabels?: () => void; onHandOver?: () => void; onDelete?: () => void;
  onApi?: () => void;
}) {
  const t = useMessages(platformMessages);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const close = () => setAnchor(null);
  if (!onOpen && !onEdit && !onLabels && !onHandOver && !onDelete && !onApi) return null;
  return (
    <>
      <IconButton size="small" aria-label={t('actions', { name })} onClick={event => setAnchor(event.currentTarget)}>
        <MoreVert fontSize="small" />
      </IconButton>
      <Menu anchorEl={anchor} open={!!anchor} onClose={close}>
        {onOpen && (
          <MenuItem onClick={() => { close(); onOpen(); }}>
            <ListItemIcon><OpenInFull fontSize="small" /></ListItemIcon>{t('fullView')}
          </MenuItem>
        )}
        {onOpen && (onEdit || onLabels || onHandOver || onDelete) && <Divider />}
        {onEdit && (
          <MenuItem onClick={() => { close(); onEdit(); }}>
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
        {onApi && (
          <MenuItem onClick={() => { close(); onApi(); }}>
            <ListItemIcon><CodeOutlined fontSize="small" /></ListItemIcon>{t('api')}
          </MenuItem>
        )}
        {onDelete && (
          <MenuItem onClick={() => { close(); onDelete(); }} sx={{ color: 'error.main' }}>
            <ListItemIcon><DeleteOutline fontSize="small" color="error" /></ListItemIcon>{t('delete')}
          </MenuItem>
        )}
      </Menu>
    </>
  );
}
