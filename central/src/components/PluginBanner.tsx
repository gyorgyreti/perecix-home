import { Box, Button, CircularProgress, Typography } from '@mui/material';
import ExtensionOffOutlined from '@mui/icons-material/ExtensionOffOutlined';
import { useI18n, useMessages, type PluginNotice } from '@george-home/shared-ui';
import { pluginMessages, type PluginKey } from '../pluginMessages';
import { reasonText } from './PluginsPanel';

/**
 * Turned-on plugins that should run on the central but are not there (yet), under the update bar on every page:
 * being installed (with its progress), waiting, no internet to fetch it, or not possible there (with the reasons).
 * An admin gets a link to the plugins page.
 */
export function PluginBanner({ notice, admin, onOpen }: { notice: PluginNotice[] | undefined; admin: boolean; onOpen: () => void }) {
  const t = useMessages(pluginMessages);
  const { language } = useI18n();
  if (!notice?.length) return null;
  return (
    <Box role="status" sx={{ bgcolor: '#ef6c00', color: '#fff', px: 2, py: 0.75 }}>
      {notice.map(item => (
        <Box key={item.id} sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          {item.state === 'installing' ? <CircularProgress size={18} sx={{ color: 'inherit' }} /> : <ExtensionOffOutlined fontSize="small" />}
          <Typography variant="body2" sx={{ flex: 1 }}>
            {t(`banner_${item.state}` as PluginKey, {
              name: (language === 'hu' ? item.name_hu : null) || item.name, progress: item.progress ?? 0,
              reasons: item.reasons.map(reason => reasonText(t, reason)).join('; '),
            })}
          </Typography>
          {admin && <Button size="small" color="inherit" onClick={onOpen}>{t('bannerMore')}</Button>}
        </Box>
      ))}
    </Box>
  );
}
