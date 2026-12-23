import { Box, Button, Card, Chip, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, IconButton, Stack, Tab, Tabs, Typography } from '@mui/material';
import ArrowBack from '@mui/icons-material/ArrowBack';
import VisibilityOutlined from '@mui/icons-material/VisibilityOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import { useCallback, useEffect, useRef, useState } from 'react';
import { DeviceAnalytics } from '../analytics/DeviceAnalytics';
import { ItemMenu } from '../components/ItemMenu';
import { useDurationText, useOfflineSince } from '../components/useOfflineSince';
import { useLocalized, useMessages } from '../i18n';
import { platformMessages } from '../messages';
import { DeviceSettingsPanel, type DeviceSettingsApi } from '../settings/DeviceSettingsPanel';
import { settingsMessages } from '../settings/messages';
import type { AnalyticsData, AnalyticsRange } from '../types';
import { driverQuality } from '../capabilities/driverData';
import { SimulationPanel } from '../capabilities/SimulationPanel';
import { kindLabelOf, type AnyDeviceDefinition, type DeviceViewProps } from './definition';
import { Panel } from '../components/Panel';
import { ink, tint } from '../theme';

export type FullViewTab = 'control' | 'analytics' | 'settings';

export interface DeviceFullViewProps {
  definition: AnyDeviceDefinition;
  view: DeviceViewProps;
  name: string;
  locationName: string;
  onBack: () => void;
  /** Rename and delete are offered only when given. */
  onRename?: () => void;
  onDelete?: () => void;
  /** Admins, real devices: hand the device to another controller. */
  onHandOver?: () => void;
  /** The device's API page (its own OpenAPI description, tried out there). */
  onApi?: () => void;
  onLabels?: () => void;
  /** Shown to a user who may only view the device. */
  onRequestControl?: () => void;
  /** Loads the device's analytics from its local controller; the tab shows if the package defines analytics. */
  loadAnalytics?: (range: AnalyticsRange) => Promise<AnalyticsData>;
  /** Reads and changes the device's settings on its local controller; the settings tab shows if given. */
  settings?: DeviceSettingsApi;
  /** Admins, real devices: the device's diagnostics report from its controller (offered as a download). */
  loadDiagnostics?: () => Promise<unknown>;
  /** The open tab, when the page keeps it (e.g. in the address); otherwise the view keeps it itself. */
  tab?: FullViewTab;
  onTabChange?: (tab: FullViewTab) => void;
}

/** Full-screen page of one device: platform header, then tabs for control, analytics and settings. */
export function DeviceFullView(props: DeviceFullViewProps) {
  const { definition, view, name, locationName, onBack, onRename, onDelete, onHandOver, onLabels, onApi, onRequestControl, loadAnalytics, settings } = props;
  const t = useMessages(platformMessages);
  const st = useMessages(settingsMessages);
  const localized = useLocalized();
  const duration = useDurationText();
  const FullView = definition.FullView;
  const offlineFor = useOfflineSince(view.online);
  const active = view.online && !!definition.isActive?.(view.device);
  const [ownTab, setOwnTab] = useState<FullViewTab>('control');
  const tabs: FullViewTab[] = ['control', ...(definition.analytics && loadAnalytics ? ['analytics' as const] : []),
    ...(settings ? ['settings' as const] : [])];
  const requested = props.tab ?? ownTab;
  const tab = tabs.includes(requested) ? requested : 'control';
  // Unsaved settings are confirmed before leaving the tab or the page.
  const dirty = useRef(false);
  const [leaving, setLeaving] = useState<(() => void) | null>(null);
  const onDirtyChange = useCallback((value: boolean) => { dirty.current = value; }, []);
  const guarded = useCallback((go: () => void) => {
    if (dirty.current) setLeaving(() => go);
    else go();
  }, []);
  const back = useCallback(() => guarded(onBack), [guarded, onBack]);

  const selectTab = (next: FullViewTab) => guarded(() => {
    dirty.current = false;
    setOwnTab(next);
    props.onTabChange?.(next);
  });

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [tab]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !document.querySelector('.MuiModal-root')) back();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [back]);

  const label = (value: FullViewTab) => st(value === 'control' ? 'tabControl' : value === 'analytics' ? 'tabAnalytics' : 'tabSettings');

  return (
    <Box component="section" aria-label={`${name} – ${t('fullView').toLowerCase()}`}>
      <Stack direction="row" alignItems="center" gap={{ xs: 1.25, sm: 2 }} mb={tabs.length > 1 ? 2.5 : 3}>
        <IconButton aria-label={t('back')} onClick={back} sx={theme => ({ bgcolor: ink(theme, 0.05), '&:hover': { bgcolor: ink(theme, 0.1) } })}>
          <ArrowBack />
        </IconButton>
        <Box aria-hidden sx={theme => ({
          width: { xs: 48, sm: 60 }, height: { xs: 48, sm: 60 }, borderRadius: { xs: '15px', sm: '18px' }, flexShrink: 0,
          display: 'grid', placeItems: 'center', transition: 'background 250ms, box-shadow 250ms',
          color: active ? 'secondary.main' : 'text.primary',
          background: active ? `linear-gradient(145deg, ${tint(theme, 'secondary', 0.28)}, ${tint(theme, 'secondary', 0.1)})`
            : `linear-gradient(145deg, ${ink(theme, 0.09)}, ${ink(theme, 0.03)})`,
          boxShadow: active ? `0 8px 28px -10px ${tint(theme, 'secondary', 0.6)}` : 'none',
          border: '1px solid', borderColor: active ? tint(theme, 'secondary', 0.3) : ink(theme, 0.06),
          '& .MuiSvgIcon-root': { fontSize: { xs: 26, sm: 30 } },
        })}>
          {definition.icon(view.device, view.online)}
        </Box>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography variant="h5" component="h1" noWrap sx={{ fontSize: { xs: '1.3rem', sm: '1.6rem' } }}>{name}</Typography>
          <Stack direction="row" alignItems="center" gap={0.75} flexWrap="wrap" useFlexGap sx={{ mt: 0.25 }}>
            <Typography variant="body2" color="text.secondary" noWrap>
              {locationName} · {localized(kindLabelOf(definition, view.device))}
            </Typography>
            {driverQuality(view.device.driver) === 'draft' && (
              <Chip component="span" size="small" color="warning" variant="outlined" sx={{ height: 20 }}
                label={st('experimental')} title={st('experimentalHint')} />
            )}
            {view.device.simulated && (
              <Chip component="span" size="small" color="info" variant="outlined" sx={{ height: 20 }}
                label={st('simulated')} title={st('simulatedHint')} />
            )}
            {(view.device.tags ?? []).map(tag => (
              <Chip key={tag} component="span" size="small" variant="outlined" sx={{ height: 20 }} label={tag} />
            ))}
          </Stack>
        </Box>
        <StatusPill tone={!view.online ? 'neutral' : view.pending ? 'warning' : 'success'}
          label={!view.online ? (offlineFor !== null ? t('offlineFor', { duration: duration(offlineFor) }) : t('offline'))
            : view.pending ? t('pending') : t('online')} />
        <ItemMenu name={name} onEdit={onRename} onLabels={onLabels} onHandOver={onHandOver} onApi={onApi} onDelete={onDelete} />
      </Stack>
      {view.device.protected && (
        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap mb={tabs.length > 1 ? 1.5 : 3}>
          <Chip size="small" variant="outlined" icon={<LockOutlined />} label={t('protectedDevice')} />
          <Typography variant="body2" color="text.secondary">{t('protectedHint')}</Typography>
        </Stack>
      )}
      {view.readOnly && !view.device.protected && (
        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap mb={tabs.length > 1 ? 1.5 : 3}>
          <Chip size="small" variant="outlined" icon={<VisibilityOutlined />} label={t('viewOnly')} />
          <Typography variant="body2" color="text.secondary">{t('viewOnlyHint')}</Typography>
          {onRequestControl && <Button size="small" onClick={onRequestControl}>{t('requestControl')}</Button>}
        </Stack>
      )}
      {tabs.length > 1 && (
        <Tabs value={tab} onChange={(_, next: FullViewTab) => selectTab(next)} aria-label={st('tabsLabel')}
          variant="scrollable" scrollButtons={false}
          sx={theme => ({ mb: 3, minHeight: 0, display: 'inline-flex', maxWidth: '100%', p: 0.5, borderRadius: '14px',
            bgcolor: ink(theme, 0.05), border: '1px solid', borderColor: ink(theme, 0.05),
            '& .MuiTabs-indicator': { display: 'none' },
            '& .MuiTab-root': { minHeight: 38, py: 0.75, px: 2.25, borderRadius: '10px', color: 'text.secondary', transition: 'background-color 150ms, color 150ms' },
            '& .MuiTab-root.Mui-selected': { color: 'text.primary', bgcolor: ink(theme, 0.1), boxShadow: '0 1px 2px rgba(0,0,0,0.25)' },
          })}>
          {tabs.map(value => <Tab key={value} value={value} label={label(value)} id={`device-tab-${value}`} aria-controls={`device-panel-${value}`} />)}
        </Tabs>
      )}
      <Box role={tabs.length > 1 ? 'tabpanel' : undefined} id={`device-panel-${tab}`} aria-labelledby={tabs.length > 1 ? `device-tab-${tab}` : undefined}>
        {tab === 'control' && (panelled(FullView) ? (
          // A view made of its own panels (the capability views): laid out as they are.
          <Box sx={{ opacity: view.online ? 1 : 0.75, transition: 'opacity 400ms' }}><FullView {...view} /></Box>
        ) : (
          <Panel hero sx={{ opacity: view.online ? 1 : 0.75, transition: 'opacity 400ms' }}>
            <FullView {...view} />
          </Panel>
        ))}
        {/* A simulated device: what a person would do at the real one (admins). */}
        {tab === 'control' && view.device.simulated && view.simulate && !!view.device.simulations?.length && (
          <Box mt={2}>
            <SimulationPanel events={view.device.simulations as { id: string; label: { hu: string; en: string } }[]} onSimulate={view.simulate} />
          </Box>
        )}
        {tab === 'analytics' && definition.analytics && loadAnalytics && <DeviceAnalytics spec={definition.analytics} load={loadAnalytics} device={view.device} />}
        {tab === 'settings' && settings && (
          <DeviceSettingsPanel definition={definition} device={view.device} online={view.online} name={name}
            api={settings} onDirtyChange={onDirtyChange} />
        )}
        {tab === 'settings' && props.loadDiagnostics && <DiagnosticsDownload name={name} load={props.loadDiagnostics} />}
      </Box>
      <Dialog open={!!leaving} onClose={() => setLeaving(null)} fullWidth maxWidth="xs">
        <DialogTitle>{st('leaveTitle')}</DialogTitle>
        <DialogContent><DialogContentText>{st('leaveText')}</DialogContentText></DialogContent>
        <DialogActions>
          <Button onClick={() => setLeaving(null)}>{st('stay')}</Button>
          <Button color="error" variant="contained" onClick={() => {
            const go = leaving;
            dirty.current = false;
            setLeaving(null);
            go?.();
          }}>{st('leave')}</Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}

/** Whether a full view lays itself out on panels (the capability views); others get one panel around them. */
export function panelled(view: unknown) {
  return !!(view as { panels?: boolean } | undefined)?.panels;
}

/** The device's state on the header: a soft pill with a dot (green online, amber waiting, grey offline). */
function StatusPill({ tone, label }: { tone: 'success' | 'warning' | 'neutral'; label: string }) {
  return (
    <Stack direction="row" alignItems="center" gap={0.75} role="status" sx={theme => ({
      px: 1.25, py: 0.5, borderRadius: 99, flexShrink: 0,
      bgcolor: tone === 'neutral' ? ink(theme, 0.06) : tint(theme, tone, 0.12),
      border: '1px solid', borderColor: tone === 'neutral' ? ink(theme, 0.08) : tint(theme, tone, 0.25),
    })}>
      <Box sx={theme => ({ width: 8, height: 8, borderRadius: '50%', bgcolor: tone === 'neutral' ? 'text.disabled' : `${tone}.main`,
        boxShadow: tone === 'neutral' ? 'none' : `0 0 0 3px ${tint(theme, tone, 0.2)}` })} />
      <Typography variant="caption" fontWeight={600} color={tone === 'neutral' ? 'text.secondary' : `${tone}.main`} noWrap>{label}</Typography>
    </Stack>
  );
}

/** Downloads the device's diagnostics report (a JSON file to attach to a bug report; it holds no secrets). */
function DiagnosticsDownload({ name, load }: { name: string; load: () => Promise<unknown> }) {
  const st = useMessages(settingsMessages);
  const [state, setState] = useState<'idle' | 'busy' | 'failed'>('idle');
  async function download() {
    setState('busy');
    try {
      const report = await load();
      const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
      const link = document.createElement('a');
      link.href = URL.createObjectURL(blob);
      link.download = `diagnosztika-${name.replace(/[^\p{L}\p{N}_-]+/gu, '-')}.json`;
      link.click();
      URL.revokeObjectURL(link.href);
      setState('idle');
    } catch {
      setState('failed');
    }
  }
  return (
    <Card sx={{ p: { xs: 2, sm: 3 }, mt: 2 }}>
      <Typography variant="h6" component="h2">{st('diagnostics')}</Typography>
      <Typography variant="body2" color="text.secondary" mt={0.5} mb={1.5}>{st('diagnosticsHint')}</Typography>
      <Button variant="outlined" onClick={download} disabled={state === 'busy'}>{st('diagnosticsDownload')}</Button>
      {state === 'failed' && <Typography variant="body2" color="error.main" mt={1}>{st('diagnosticsFailed')}</Typography>}
    </Card>
  );
}
