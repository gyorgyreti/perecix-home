import { Alert, Box, Button, Card, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, FormControlLabel, LinearProgress, MenuItem, Snackbar, Stack, Switch, TextField, Tooltip, Typography } from '@mui/material';
import ExtensionOutlined from '@mui/icons-material/ExtensionOutlined';
import VolumeUpOutlined from '@mui/icons-material/VolumeUpOutlined';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ApiError, useI18n, useMessages, type PluginReason } from '@george-home/shared-ui';
import type { CentralApi, PluginInfo, PluginOnController, PluginSettingValue } from '../data/api';
import { pluginMessages, type PluginKey } from '../pluginMessages';

type T = (key: PluginKey, vars?: Record<string, string | number>) => string;

/** "reason_<code>" in words; an unknown code as it is. */
export function reasonText(t: T, reason: PluginReason) {
  const key = `reason_${reason.code}` as PluginKey;
  return key in pluginMessages.hu ? t(key, { detail: reason.detail ?? '' }) : reason.code;
}

function errorText(t: T, reason: unknown) {
  if (reason instanceof ApiError && reason.code) {
    const key = `error_${reason.code}` as PluginKey;
    if (key in pluginMessages.hu) return t(key);
  }
  return reason instanceof Error ? reason.message : String(reason);
}

const STATE_COLOR: Partial<Record<PluginOnController['state'], 'success' | 'info' | 'warning' | 'error' | 'default'>> = {
  installed: 'success', waiting: 'info', downloading: 'info', installing: 'info', removing: 'info',
  failed: 'error', not_possible: 'warning', too_old: 'warning', not_here: 'default', offline: 'default',
};

/** Admin → Plugins: every plugin of the release, turned on with its licence and the plugins it needs, its settings,
 * and on each controller whether it is there, on its way, or why it cannot be. */
export function PluginsPanel({ api, refreshKey }: { api: CentralApi; refreshKey?: string }) {
  const t = useMessages(pluginMessages);
  const { language } = useI18n();
  const [plugins, setPlugins] = useState<PluginInfo[]>();
  const [failure, setFailure] = useState('');
  const [notice, setNotice] = useState('');
  const [enabling, setEnabling] = useState<PluginInfo | null>(null);
  const [licence, setLicence] = useState<{ name: string; text: string } | null>(null);

  const reload = useCallback(async () => {
    try {
      setPlugins(await api.getPlugins!());
    } catch (reason) {
      setFailure(errorText(t, reason));
    }
  }, [api, t]);
  useEffect(() => { void reload(); }, [reload, refreshKey]);
  // While something is on its way, the states are read again every few seconds.
  const moving = plugins?.some(plugin => plugin.controllers.some(item => ['waiting', 'downloading', 'installing', 'removing'].includes(item.state)));
  useEffect(() => {
    if (!moving) return;
    const timer = setInterval(() => void reload(), 3000);
    return () => clearInterval(timer);
  }, [moving, reload]);

  const byId = useMemo(() => new Map((plugins ?? []).map(plugin => [plugin.id, plugin])), [plugins]);
  const nameOf = useCallback((id: string) => {
    const plugin = byId.get(id);
    return plugin ? (language === 'hu' ? plugin.name_hu : plugin.name) : id;
  }, [byId, language]);

  const act = async (action: () => Promise<PluginInfo[]>, done: string) => {
    try {
      setPlugins(await action());
      setNotice(done);
      setFailure('');
      return true;
    } catch (reason) {
      setFailure(errorText(t, reason));
      return false;
    }
  };

  /** Turning on: at once if nothing more is needed, else the dialog with the needed plugins and the licences. */
  const turnOn = (plugin: PluginInfo) => {
    const missing = plugin.needs.filter(id => !byId.get(id)?.enabled);
    const licences = [plugin, ...missing.map(id => byId.get(id)!)].filter(item => item && item.licence.accept && !item.licence.accepted);
    if (!missing.length && !licences.length) {
      void act(() => api.enablePlugin!(plugin.id, false, false), t('turnedOn', { names: nameOf(plugin.id) }));
    } else {
      setEnabling(plugin);
    }
  };

  const showLicence = async (plugin: PluginInfo) => {
    try {
      setLicence({ name: nameOf(plugin.id), text: await api.getPluginLicence!(plugin.id) });
    } catch (reason) {
      setFailure(errorText(t, reason));
    }
  };

  if (!plugins) return failure ? <Alert severity="error">{failure}</Alert> : <Box sx={{ display: 'grid', placeItems: 'center', py: 6 }}><CircularProgress /></Box>;
  return (
    <Stack spacing={2}>
      <Typography color="text.secondary">{t('intro')}</Typography>
      {failure && <Alert severity="error" onClose={() => setFailure('')}>{failure}</Alert>}
      {!plugins.length && <Typography>{t('empty')}</Typography>}
      {plugins.map(plugin => (
        <PluginCard key={plugin.id} plugin={plugin} t={t} language={language} nameOf={nameOf}
          onTurnOn={() => turnOn(plugin)}
          onTurnOff={() => void act(() => api.disablePlugin!(plugin.id), t('turnedOff', { name: nameOf(plugin.id) }))}
          onLicence={() => void showLicence(plugin)}
          onSave={values => act(() => api.setPluginSettings!(plugin.id, values), t('saved'))}
          onTry={plugin.provides?.tts && api.tryVoice ? values => {
            void api.tryVoice!({ voice: String(values.voice), speed: String(values.speed) }).catch(reason => setFailure(errorText(t, reason)));
          } : undefined} />
      ))}
      {enabling && (
        <EnableDialog plugin={enabling} byId={byId} t={t} nameOf={nameOf} onClose={() => setEnabling(null)}
          onLicence={item => void showLicence(item)}
          onConfirm={(accept, withRequirements) => {
            const names = [...enabling.needs.filter(id => !byId.get(id)?.enabled), enabling.id].map(nameOf).join(', ');
            void act(() => api.enablePlugin!(enabling.id, accept, withRequirements), t('turnedOn', { names }))
              .then(ok => { if (ok) setEnabling(null); });
          }} />
      )}
      <Dialog open={!!licence} onClose={() => setLicence(null)} maxWidth="md" fullWidth>
        <DialogTitle>{licence?.name}</DialogTitle>
        <DialogContent>
          <Box component="pre" sx={{ whiteSpace: 'pre-wrap', fontSize: 13, m: 0 }}>{licence?.text}</Box>
        </DialogContent>
        <DialogActions><Button onClick={() => setLicence(null)}>{t('close')}</Button></DialogActions>
      </Dialog>
      <Snackbar open={!!notice} autoHideDuration={4000} onClose={() => setNotice('')} message={notice}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }} />
    </Stack>
  );
}

function PluginCard({ plugin, t, language, nameOf, onTurnOn, onTurnOff, onLicence, onSave, onTry }: {
  plugin: PluginInfo; t: T; language: string; nameOf: (id: string) => string;
  onTurnOn: () => void; onTurnOff: () => void; onLicence: () => void;
  onSave: (values: Record<string, PluginSettingValue>) => Promise<boolean>;
  onTry?: (values: Record<string, PluginSettingValue>) => void;
}) {
  const name = language === 'hu' ? plugin.name_hu : plugin.name;
  const blocked = plugin.enabled && plugin.needed_by.length > 0;
  const runs = `runs_${plugin.runs_on}` as PluginKey;
  return (
    <Card component="article" aria-label={name} sx={{ p: 2 }}>
      <Stack spacing={1.5}>
        <Stack direction="row" spacing={1.5} alignItems="flex-start">
          <ExtensionOutlined color={plugin.enabled ? 'primary' : 'disabled'} sx={{ mt: 0.3 }} />
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
              <Typography fontWeight={650}>{name}</Typography>
              <Chip size="small" label={t(plugin.criticality === 'essential' ? 'essential' : 'optional')}
                color={plugin.criticality === 'essential' ? 'secondary' : 'default'} variant="outlined" />
              {plugin.stage !== 'stable' && <Chip size="small" color={plugin.stage === 'deprecated' ? 'warning' : 'info'}
                label={t(`stage_${plugin.stage}` as PluginKey)} variant="outlined" />}
              <Chip size="small" label={t(runs)} variant="outlined" />
            </Stack>
            <Typography variant="body2" sx={{ mt: 0.5 }}>{language === 'hu' ? plugin.description_hu : plugin.description}</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
              {[plugin.size.download_mb != null && t('size', { download: plugin.size.download_mb, installed: plugin.size.installed_mb ?? '?' }),
                plugin.licence.name && t('licence', { name: plugin.licence.name }),
                plugin.needs.length > 0 && t('needs', { names: plugin.needs.map(nameOf).join(', ') }),
                plugin.needed_by.length > 0 && t('neededBy', { names: plugin.needed_by.map(nameOf).join(', ') }),
                plugin.conflicts.length > 0 && t('conflicts', { names: plugin.conflicts.map(nameOf).join(', ') })]
                .filter(Boolean).join(' · ')}
            </Typography>
            {plugin.criticality === 'essential' && <Typography variant="body2" color="text.secondary">{t('essentialHint')}</Typography>}
          </Box>
          <FormControlLabel labelPlacement="start" label={t(plugin.enabled ? 'on' : 'off')}
            control={<Switch checked={plugin.enabled} disabled={blocked || (!plugin.enabled && plugin.stage === 'deprecated')}
              inputProps={{ 'aria-label': t(plugin.enabled ? 'turnOff' : 'turnOn') }}
              onChange={() => (plugin.enabled ? onTurnOff() : onTurnOn())} />} />
        </Stack>
        {blocked && <Typography variant="body2" color="text.secondary">{t('error_needed_by')}</Typography>}
        {plugin.licence.has_text && <Box><Button size="small" onClick={onLicence}>{t('licenceShow')}</Button></Box>}
        {plugin.enabled && plugin.controllers.length > 0 && (
          <Box>
            <Typography variant="subtitle2" gutterBottom>{t('controllers')}</Typography>
            <Stack spacing={0.75}>
              {plugin.controllers.map(item => <ControllerRow key={item.controller} item={item} t={t} />)}
            </Stack>
          </Box>
        )}
        {plugin.enabled && Object.keys(plugin.settings_schema).length > 0 && (
          <SettingsForm plugin={plugin} t={t} language={language} onSave={onSave} onTry={onTry} />
        )}
      </Stack>
    </Card>
  );
}

function ControllerRow({ item, t }: { item: PluginOnController; t: T }) {
  const busy = item.state === 'downloading' || item.state === 'installing';
  return (
    <Box>
      <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
        <Typography variant="body2" sx={{ minWidth: 140 }}>
          {item.name}{item.central ? ` (${t('central')})` : ''}{item.online === false ? ` · ${t('offline')}` : ''}
        </Typography>
        <Chip size="small" color={STATE_COLOR[item.state] ?? 'default'} variant={item.state === 'not_here' ? 'outlined' : 'filled'}
          label={t(`state_${item.state}` as PluginKey, { progress: item.progress ?? 0, error: item.error === 'not_signed' ? t('error_not_signed') : item.error ?? '' })} />
        {item.reasons.length > 0 && (
          <Typography variant="body2" color="text.secondary">{item.reasons.map(reason => reasonText(t, reason)).join('; ')}</Typography>
        )}
      </Stack>
      {busy && <LinearProgress variant="determinate" value={item.progress ?? 0} sx={{ mt: 0.5, maxWidth: 320 }} />}
    </Box>
  );
}

function SettingsForm({ plugin, t, language, onSave, onTry }: {
  plugin: PluginInfo; t: T; language: string; onSave: (values: Record<string, PluginSettingValue>) => Promise<boolean>;
  /** A voice plugin: its chosen (unsaved) settings heard on the central's speaker. */
  onTry?: (values: Record<string, PluginSettingValue>) => void;
}) {
  const [draft, setDraft] = useState(plugin.settings);
  const [saving, setSaving] = useState(false);
  // Only a real change from the central resets the form (the list is read again every few seconds while something moves).
  const stored = JSON.stringify(plugin.settings);
  useEffect(() => setDraft(JSON.parse(stored) as Record<string, PluginSettingValue>), [stored]);
  const changed = Object.keys(draft).some(key => draft[key] !== plugin.settings[key]);
  const set = (key: string, value: PluginSettingValue) => setDraft(current => ({ ...current, [key]: value }));
  return (
    <Box>
      <Typography variant="subtitle2" gutterBottom>{t('settings')}</Typography>
      <Stack spacing={1.5} sx={{ maxWidth: 420 }}>
        {Object.entries(plugin.settings_schema).map(([key, spec]) => {
          const label = (language === 'hu' ? spec.label_hu : spec.label) ?? key;
          const value = draft[key] ?? spec.default ?? '';
          if (spec.type === 'boolean') {
            return <FormControlLabel key={key} label={label}
              control={<Switch checked={value === true} onChange={event => set(key, event.target.checked)} />} />;
          }
          if (spec.type === 'enum') {
            return (
              <TextField key={key} select size="small" label={label} value={value} onChange={event => set(key, event.target.value)}>
                {(spec.values ?? []).map(option => <MenuItem key={option} value={option}>
                  {(language === 'hu' ? spec.titles_hu : spec.titles)?.[option] ?? option}</MenuItem>)}
              </TextField>
            );
          }
          const numeric = spec.type === 'integer' || spec.type === 'number';
          return (
            <TextField key={key} size="small" label={label} value={value} type={numeric ? 'number' : 'text'}
              inputProps={numeric ? { min: spec.min, max: spec.max, step: spec.type === 'integer' ? 1 : 'any' } : undefined}
              onChange={event => set(key, numeric ? Number(event.target.value) : event.target.value)} />
          );
        })}
        <Stack direction="row" gap={1}>
          <Button variant="contained" size="small" disabled={!changed || saving}
            onClick={() => { setSaving(true); void onSave(draft).finally(() => setSaving(false)); }}>{t('save')}</Button>
          {onTry && (
            <Tooltip title={t('tryVoiceHint')}>
              <Button size="small" startIcon={<VolumeUpOutlined />} data-testid="plugin-try-voice" onClick={() => onTry(draft)}>
                {t('tryVoice')}</Button>
            </Tooltip>
          )}
        </Stack>
      </Stack>
    </Box>
  );
}

function EnableDialog({ plugin, byId, t, nameOf, onClose, onConfirm, onLicence }: {
  plugin: PluginInfo; byId: Map<string, PluginInfo>; t: T; nameOf: (id: string) => string;
  onClose: () => void; onConfirm: (accept: boolean, withRequirements: boolean) => void; onLicence: (plugin: PluginInfo) => void;
}) {
  const missing = plugin.needs.filter(id => !byId.get(id)?.enabled);
  const licences = [...missing.map(id => byId.get(id)!).filter(Boolean), plugin].filter(item => item.licence.accept && !item.licence.accepted);
  const [accepted, setAccepted] = useState(false);
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{t('enableTitle', { name: nameOf(plugin.id) })}</DialogTitle>
      <DialogContent>
        <Stack spacing={1.5}>
          {missing.length > 0 && <DialogContentText>{t('enableNeeds', { names: missing.map(nameOf).join(', ') })}</DialogContentText>}
          {licences.length > 0 && (
            <>
              <DialogContentText>{t(licences.length > 1 ? 'enableLicenceMany' : 'enableLicence')}</DialogContentText>
              {licences.map(item => (
                <Stack key={item.id} direction="row" spacing={1} alignItems="center">
                  <Typography>{nameOf(item.id)}: {item.licence.name}</Typography>
                  {item.licence.has_text && <Button size="small" onClick={() => onLicence(item)}>{t('licenceShow')}</Button>}
                </Stack>
              ))}
              <FormControlLabel label={t(licences.length > 1 ? 'acceptMany' : 'accept')}
                control={<Checkbox checked={accepted} onChange={event => setAccepted(event.target.checked)} />} />
            </>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{t('cancel')}</Button>
        <Button variant="contained" disabled={licences.length > 0 && !accepted}
          onClick={() => onConfirm(licences.length > 0, missing.length > 0)}>
          {missing.length > 0 ? t('enableAll') : t('turnOn')}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
