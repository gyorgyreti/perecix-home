import { Avatar, Divider, IconButton, ListItemIcon, ListItemText, ListSubheader, Menu, MenuItem, Tooltip } from '@mui/material';
import { useColorScheme } from '@mui/material/styles';
import Check from '@mui/icons-material/Check';
import Logout from '@mui/icons-material/Logout';
import SettingsOutlined from '@mui/icons-material/SettingsOutlined';
import Translate from '@mui/icons-material/Translate';
import { useState } from 'react';
import { LANGUAGES, useI18n, useMessages, type AccountSummary, type Language } from '@george-home/shared-ui';
import { accountMessages } from '../accountMessages';
import { appMessages } from '../messages';

type Mode = 'system' | 'light' | 'dark';

function useThemeOptions() {
  const t = useMessages(appMessages);
  const { mode, setMode } = useColorScheme();
  const options: [Mode, string][] = [['system', t('themeSystem')], ['light', t('themeLight')], ['dark', t('themeDark')]];
  return { mode, setMode, options };
}

/** Account menu in the app bar: settings, language, theme and sign-out. */
export function AccountMenu({ account, onSettings, onLogout }: {
  account: AccountSummary; onSettings: () => void; onLogout: () => void;
}) {
  const t = useMessages(appMessages);
  const at = useMessages(accountMessages);
  const username = account.name;
  const { language, setLanguage } = useI18n();
  const { mode, setMode, options } = useThemeOptions();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const close = () => setAnchor(null);
  return (
    <>
      <Tooltip title={t('account', { name: username })}>
        <IconButton aria-label={t('account', { name: username })} onClick={event => setAnchor(event.currentTarget)}>
          <Avatar sx={{ width: 32, height: 32, bgcolor: 'primary.main', fontSize: 15 }}>{username.slice(0, 1).toUpperCase()}</Avatar>
        </IconButton>
      </Tooltip>
      <Menu anchorEl={anchor} open={!!anchor} onClose={close} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'right' }} slotProps={{ paper: { sx: { minWidth: 220 } } }}>
        <ListItemText sx={{ px: 2, py: 1 }} primary={username}
          secondary={`${account.email} · ${account.role === 'admin' ? at('roleAdmin') : at('roleUser')}`} />
        <MenuItem onClick={() => { close(); onSettings(); }}>
          <ListItemIcon><SettingsOutlined fontSize="small" /></ListItemIcon>{t('settings')}
        </MenuItem>
        <Divider />
        <ListSubheader sx={{ bgcolor: 'transparent', lineHeight: '32px' }}>{t('language')}</ListSubheader>
        {LANGUAGES.map(option => (
          <MenuItem key={option.code} selected={option.code === language} lang={option.code}
            onClick={() => { close(); setLanguage(option.code); }}>
            <ListItemIcon>{option.code === language && <Check fontSize="small" />}</ListItemIcon>
            <ListItemText>{option.label}</ListItemText>
          </MenuItem>
        ))}
        <Divider />
        <ListSubheader sx={{ bgcolor: 'transparent', lineHeight: '32px' }}>{t('theme')}</ListSubheader>
        {options.map(([value, label]) => (
          <MenuItem key={value} selected={value === mode} onClick={() => { close(); setMode(value); }}>
            <ListItemIcon>{value === mode && <Check fontSize="small" />}</ListItemIcon>
            <ListItemText>{label}</ListItemText>
          </MenuItem>
        ))}
        <Divider />
        <MenuItem onClick={() => { close(); onLogout(); }}>
          <ListItemIcon><Logout fontSize="small" /></ListItemIcon>{t('logout')}
        </MenuItem>
      </Menu>
    </>
  );
}

/** Before sign-in: language and theme choice without an account. */
export function GuestMenu() {
  const t = useMessages(appMessages);
  const { language, setLanguage } = useI18n();
  const { mode, setMode, options } = useThemeOptions();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const close = () => setAnchor(null);
  return (
    <>
      <Tooltip title={`${t('language')} · ${t('theme')}`}>
        <IconButton aria-label={`${t('language')} · ${t('theme')}`} onClick={event => setAnchor(event.currentTarget)}>
          <Translate />
        </IconButton>
      </Tooltip>
      <Menu anchorEl={anchor} open={!!anchor} onClose={close}>
        <ListSubheader sx={{ bgcolor: 'transparent', lineHeight: '32px' }}>{t('language')}</ListSubheader>
        {LANGUAGES.map(option => (
          <MenuItem key={option.code} selected={option.code === language} lang={option.code}
            onClick={() => { close(); setLanguage(option.code as Language); }}>
            <ListItemIcon>{option.code === language && <Check fontSize="small" />}</ListItemIcon>
            <ListItemText>{option.label}</ListItemText>
          </MenuItem>
        ))}
        <Divider />
        <ListSubheader sx={{ bgcolor: 'transparent', lineHeight: '32px' }}>{t('theme')}</ListSubheader>
        {options.map(([value, label]) => (
          <MenuItem key={value} selected={value === mode} onClick={() => { close(); setMode(value); }}>
            <ListItemIcon>{value === mode && <Check fontSize="small" />}</ListItemIcon>
            <ListItemText>{label}</ListItemText>
          </MenuItem>
        ))}
      </Menu>
    </>
  );
}
