import { Chip, Divider, ListItemText, Menu, MenuItem, Switch, Tooltip } from '@mui/material';
import MicOffOutlined from '@mui/icons-material/MicOffOutlined';
import SpeakerOutlined from '@mui/icons-material/SpeakerOutlined';
import { useState } from 'react';
import { useMessages, type SatellitesState } from '@george-home/shared-ui';
import { satelliteMessages } from '../satelliteMessages';

const BUSY = ['checking', 'hearing', 'answering'];

/** The home's other microphones in the header (every page, for everyone): which one hears something now, and a list
 * where anyone mutes one or all of them. */
export function SatelliteIndicator({ satellites, onMute }: {
  satellites: SatellitesState | undefined; onMute?: (muted: boolean, id?: string) => void;
}) {
  const t = useMessages(satelliteMessages);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  if (!satellites?.items.length) return null;
  const busy = satellites.items.find(item => BUSY.includes(item.state));
  const quiet = satellites.muted || satellites.items.every(item => item.muted);
  const label = busy ? `${busy.name}: ${t(`state_${busy.state}`)}` : quiet ? t('chipMuted') : t('chip', { count: satellites.items.length });
  return (
    <>
      <Tooltip title={t('chipHint')}>
        <Chip size="small" color={busy ? 'secondary' : 'default'} variant={busy ? 'filled' : 'outlined'} data-testid="satellite-indicator"
          icon={quiet && !busy ? <MicOffOutlined /> : <SpeakerOutlined />} label={label} aria-haspopup="menu"
          onClick={event => setAnchor(event.currentTarget)} />
      </Tooltip>
      <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)}>
        {satellites.items.map(item => (
          <MenuItem key={item.id} disabled={!onMute || satellites.muted} onClick={() => onMute?.(!item.muted, item.id)}
            role="menuitemcheckbox" aria-checked={!item.muted && !satellites.muted}>
            <ListItemText primary={item.name} secondary={`${item.room} · ${t(`state_${item.state}`)}`} />
            <Switch edge="end" checked={!item.muted && !satellites.muted} tabIndex={-1} aria-hidden sx={{ ml: 2, pointerEvents: 'none' }} />
          </MenuItem>
        ))}
        <Divider />
        <MenuItem disabled={!onMute} onClick={() => onMute?.(!satellites.muted)} data-testid="satellites-mute-all">
          {t(satellites.muted ? 'unmuteAll' : 'muteAll')}
        </MenuItem>
      </Menu>
    </>
  );
}
