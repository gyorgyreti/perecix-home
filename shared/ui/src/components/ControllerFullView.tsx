import { uiLocale } from '../i18n';
import { Box, Button, ButtonBase, Card, Chip, IconButton, Stack, Typography, type SxProps, type Theme } from '@mui/material';
import ArrowBack from '@mui/icons-material/ArrowBack';
import ChevronRight from '@mui/icons-material/ChevronRight';
import CloudOutlined from '@mui/icons-material/CloudOutlined';
import DeveloperBoardOutlined from '@mui/icons-material/DeveloperBoardOutlined';
import ComputerOutlined from '@mui/icons-material/ComputerOutlined';
import LaptopMacOutlined from '@mui/icons-material/LaptopMacOutlined';
import ScienceOutlined from '@mui/icons-material/ScienceOutlined';
import EditOutlined from '@mui/icons-material/EditOutlined';
import AddLinkOutlined from '@mui/icons-material/AddLinkOutlined';
import CheckCircleOutline from '@mui/icons-material/CheckCircleOutline';
import RemoveCircleOutline from '@mui/icons-material/RemoveCircleOutline';
import HelpOutline from '@mui/icons-material/HelpOutline';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { useLocalized, useMessages } from '../i18n';
import { platformMessages } from '../messages';
import type { Controller, ControllerCapabilities, ControllerSystem, Device } from '../types';
import { kindLabelOf, type AnyDeviceDefinition } from '../widgets/definition';
import { DeviceIcon } from '../widgets/DeviceWidget';
import { ItemMenu } from './ItemMenu';

export interface ControllerFullViewProps {
  controller: Controller;
  name: string;
  /** The cloud "location": devices reached through the maker's cloud, no local machine. */
  cloud?: boolean;
  /** The controller's devices in display order. */
  devices: Device[];
  definitionOf: (device: Device) => AnyDeviceDefinition;
  onBack: () => void;
  onOpenDevice: (deviceId: string) => void;
  /** Rename and delete are offered only when given. */
  onRename?: () => void;
  onDelete?: () => void;
  /** Extra cards of the app (e.g. the central role), below the connection and system cards. */
  extra?: ReactNode;
  /** Admins: edit where the controller physically is. */
  onEditLocation?: () => void;
  /** Admins: find and add real devices on the controller's network. */
  onAddDevice?: () => void;
}

const CAPABILITIES: (keyof ControllerCapabilities)[] = ['ethernet', 'wifi', 'bluetooth', 'zigbee', 'gpio', 'cec'];

/** The icon of the machine a controller runs on (any machine can be a controller). */
export function MachineIcon({ system, sx }: { system?: ControllerSystem | null; sx?: SxProps<Theme> }) {
  if (system?.simulated) return <ScienceOutlined sx={sx} />;
  const kind = system?.machine?.kind;
  if (kind === 'pc' || kind === 'linux') return <ComputerOutlined sx={sx} />;
  if (kind === 'mac') return <LaptopMacOutlined sx={sx} />;
  return <DeveloperBoardOutlined sx={sx} />;
}

const gb = (mb: number) => (mb / 1024).toLocaleString(uiLocale(), { maximumFractionDigits: 1 });

/** Live "now" in seconds, ticking every few seconds for uptime and "last seen". */
function useNow(intervalMs = 5000) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now() / 1000), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
  return now;
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <Typography component="dt" color="text.secondary">{label}</Typography>
      <Typography component="dd" sx={{ m: 0, fontWeight: 500, overflowWrap: 'anywhere', fontVariantNumeric: 'tabular-nums' }}>{children}</Typography>
    </>
  );
}

/** Why a controller did not install a release (controller/release_signature.py Refused). */
const REFUSALS = ['unsigned', 'unknown_key', 'bad_signature', 'wrong_release', 'not_as_signed', 'runtime_not_signed', 'invalid_keys'] as const;

const rowsSx = { m: 0, display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1.3fr)', gap: 1, columnGap: 2 } as const;

/** Full-screen page of one controller: connection, its own system data (admins) and its devices. */
export function ControllerFullView({ controller, name, cloud = false, devices, definitionOf, onBack, onOpenDevice, onRename, onDelete, extra, onEditLocation, onAddDevice }: ControllerFullViewProps) {
  const t = useMessages(platformMessages);
  const localized = useLocalized();
  const now = useNow();

  const duration = useCallback((seconds: number) => {
    const s = Math.max(0, Math.floor(seconds));
    if (s < 60) return t('seconds', { n: s });
    if (s < 3600) return t('minutes', { n: Math.floor(s / 60) });
    if (s < 86400) return t('hoursMinutes', { h: Math.floor(s / 3600), m: Math.floor((s % 3600) / 60) });
    return t('daysHours', { d: Math.floor(s / 86400), h: Math.floor((s % 86400) / 3600) });
  }, [t]);

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !document.querySelector('.MuiModal-root')) onBack();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onBack]);

  const lastSeen = controller.last_seen ?? null;
  // The central sends the time only once a controller is gone; while it is online it was seen just now.
  const ago = controller.online ? t('justNow') : lastSeen === null ? null : now - lastSeen < 5 ? t('justNow') : t('ago', { duration: duration(now - lastSeen) });
  const system = controller.system;
  const machine = system?.machine;
  const refusal = system?.update?.state === 'failed' ? REFUSALS.find(code => code === system.update?.error) : undefined;
  const machineLabel = system?.simulated ? t('simulatedKind') : machine ? t(`machine_${machine.kind}` as 'machine_pc') : null;
  const clock = (seconds: number) => new Date(seconds * 1000).toLocaleString(uiLocale(), { dateStyle: 'medium', timeStyle: 'short' });
  const offlineFor = !controller.online && lastSeen !== null ? duration(now - lastSeen) : null;

  return (
    <Box component="section" aria-label={`${name} – ${t('fullView').toLowerCase()}`}>
      <Stack direction="row" alignItems="center" spacing={1.5} mb={3}>
        <IconButton aria-label={t('back')} onClick={onBack} edge="start"><ArrowBack /></IconButton>
        <DeviceIcon active={controller.online} size={44}>
          {cloud ? <CloudOutlined /> : <MachineIcon system={system} />}
        </DeviceIcon>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography variant="h5" component="h1" noWrap>{name}</Typography>
          <Typography variant="body2" color="text.secondary" noWrap>
            {cloud ? t('cloudKind') : controller.central ? t('centralKind') : t('controllerKind')}
            {machineLabel && ` · ${machineLabel}`} · {t('controllerId', { id: controller.id })}
          </Typography>
        </Box>
        <Chip size="small" variant={controller.online ? 'filled' : 'outlined'} color={controller.online ? 'success' : 'default'}
          label={controller.online ? t('online') : offlineFor ? t('offlineFor', { duration: offlineFor }) : t('offline')} />
        <ItemMenu name={name} onEdit={onRename} onDelete={onDelete} />
      </Stack>

      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, alignItems: 'flex-start' }}>
        <Stack spacing={2} sx={{ flex: '1 1 320px', minWidth: 0 }}>
          <Card sx={{ p: { xs: 2, sm: 3 } }}>
            <Typography variant="h6" component="h2" mb={1.5}>{t('connectionTitle')}</Typography>
            {cloud ? (
              <Typography color="text.secondary">{t('cloudHint')}</Typography>
            ) : (
              <>
                <Typography color={controller.online ? 'text.primary' : 'text.secondary'} mb={1.5}>
                  {controller.online ? t('connectionOnline') : t('controllerOffline')}
                </Typography>
                <Box component="dl" sx={rowsSx}>
                  <Row label={t('role')}>{controller.central ? t('roleCentral') : t('roleController')}</Row>
                  <Row label={t('lastSeen')}>{ago ?? t('neverSeen')}</Row>
                  {(onEditLocation || controller.location) && (
                    <Row label={t('location')}>
                      <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5 }}>
                        {controller.location ?? <Typography component="span" color="text.secondary">{t('locationEmpty')}</Typography>}
                        {onEditLocation && (
                          <IconButton size="small" aria-label={t('editLocation')} onClick={onEditLocation}><EditOutlined fontSize="small" /></IconButton>
                        )}
                      </Box>
                    </Row>
                  )}
                </Box>
              </>
            )}
          </Card>

          {!cloud && system !== undefined && (
            <Card sx={{ p: { xs: 2, sm: 3 } }}>
              <Typography variant="h6" component="h2" mb={1.5}>{t('systemTitle')}</Typography>
              {system === null ? (
                <Typography color="text.secondary">{t('systemUnknown')}</Typography>
              ) : (
                <Box component="dl" sx={rowsSx}>
                  {machine && <Row label={t('machine')}>{[machineLabel, machine.model].filter(Boolean).join(' · ')}</Row>}
                  {machine?.os && <Row label={t('os')}>{[machine.os, machine.arch].filter(Boolean).join(' · ')}</Row>}
                  <Row label={t('version')}>
                    <Box component="span" sx={{ display: 'block' }}>
                      {system.version}
                      <Typography component="span" variant="body2" color="text.secondary">
                        {' · '}{system.install ? t(system.install.signed_only ? 'autoUpdatesSigned' : 'autoUpdates') : t('fromSource')}
                      </Typography>
                    </Box>
                    {system.update && system.update.state !== 'updated' && (
                      <Typography component="span" variant="body2" sx={{ display: 'block' }}
                        color={system.update.state === 'failed' || system.update.state === 'rolled_back' ? 'warning.main' : 'info.main'}>
                        {refusal
                          ? t('update_refused', { version: system.update.version ?? '', reason: t(`update_refused_${refusal}`) })
                          : t(`update_${system.update.state}`, { version: system.update.version ?? '', progress: system.update.progress ?? 0,
                            error: system.update.error ?? '' })}
                      </Typography>
                    )}
                    {system.update?.log && (
                      <Box component="details" sx={{ mt: 0.5 }}>
                        <Box component="summary" sx={{ cursor: 'pointer', fontSize: 14 }}>{t('updateLog')}</Box>
                        <Box component="pre" sx={{ m: 0, mt: 1, p: 1.5, maxHeight: 280, overflow: 'auto', borderRadius: 1,
                          bgcolor: 'action.hover', fontSize: 12, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                          {system.update.log}
                        </Box>
                      </Box>
                    )}
                  </Row>
                  <Row label={t('uptime')}>{controller.online ? duration(now - system.started_at) : '—'}</Row>
                  <Row label={t('cpuTemp')}>
                    {system.cpu_temp_c === null
                      ? <Typography component="span" color="text.secondary">{t('notMeasured')}</Typography>
                      : `${system.cpu_temp_c.toLocaleString(uiLocale(), { maximumFractionDigits: 1 })} °C`}
                  </Row>
                  <Row label={t('diskFree')}>
                    {system.disk_free_percent === null ? '—'
                      : system.disk_free_gb != null && system.disk_total_gb != null
                        ? t('diskValue', { free: Math.round(system.disk_free_gb), total: Math.round(system.disk_total_gb), percent: Math.round(system.disk_free_percent) })
                        : `${Math.round(system.disk_free_percent)}%`}
                  </Row>
                  {machine?.memory_total_mb != null && (
                    <Row label={t('memory')}>
                      {machine.memory_available_mb != null
                        ? t('memoryValue', { free: gb(machine.memory_available_mb), total: gb(machine.memory_total_mb) })
                        : `${gb(machine.memory_total_mb)} GB`}
                    </Row>
                  )}
                  {machine?.booted_at != null && <Row label={t('machineBooted')}>{clock(machine.booted_at)}</Row>}
                  {machine?.local_ip && <Row label={t('localIp')}>{machine.local_ip}</Row>}
                  {!machine && <Row label={t('platform')}>{system.platform}</Row>}
                </Box>
              )}
              {system?.simulated && <Typography variant="body2" color="text.secondary" mt={1.5}>{t('simulatedHint')}</Typography>}
            </Card>
          )}

          {!cloud && machine && (
            <Card sx={{ p: { xs: 2, sm: 3 } }}>
              <Typography variant="h6" component="h2" mb={0.5}>{t('capabilitiesTitle')}</Typography>
              <Typography variant="body2" color="text.secondary" mb={1.5}>{t('capabilitiesHint')}</Typography>
              <Stack component="ul" spacing={1} sx={{ listStyle: 'none', m: 0, p: 0 }}>
                {CAPABILITIES.map(name => {
                  const value = machine.capabilities[name];
                  return (
                    <Stack component="li" key={name} direction="row" spacing={1.5} alignItems="flex-start">
                      {value === true ? <CheckCircleOutline color="success" fontSize="small" sx={{ mt: 0.25 }} />
                        : value === false ? <RemoveCircleOutline color="disabled" fontSize="small" sx={{ mt: 0.25 }} />
                          : <HelpOutline color="disabled" fontSize="small" sx={{ mt: 0.25 }} />}
                      <Box sx={{ flex: 1, minWidth: 0 }}>
                        <Typography fontWeight={500} color={value ? 'text.primary' : 'text.secondary'}>
                          {t(`cap_${name}` as 'cap_wifi')}
                          <Typography component="span" variant="body2" color="text.secondary">
                            {' · '}{value === true ? t('capYes') : value === false ? t('capNo') : t('capUnknown')}
                          </Typography>
                        </Typography>
                        <Typography variant="body2" color="text.secondary">{t(`cap_${name}_hint` as 'cap_wifi_hint')}</Typography>
                      </Box>
                    </Stack>
                  );
                })}
              </Stack>
            </Card>
          )}
          {extra}
        </Stack>

        <Card sx={{ p: { xs: 2, sm: 3 }, flex: '1 1 360px', minWidth: 0 }}>
          <Stack direction="row" alignItems="center" spacing={1} mb={1.5}>
            <Typography variant="h6" component="h2" sx={{ flex: 1 }}>{t('devicesTitle', { count: devices.length })}</Typography>
            {onAddDevice && <Button size="small" variant="outlined" startIcon={<AddLinkOutlined />} onClick={onAddDevice}>{t('addDevice')}</Button>}
          </Stack>
          {devices.length === 0 ? (
            <Typography color="text.secondary">{t('noDevices')}</Typography>
          ) : (
            <Stack component="ul" spacing={1} sx={{ listStyle: 'none', m: 0, p: 0 }}>
              {devices.map(device => {
                const definition = definitionOf(device);
                const online = controller.online && device.online !== false;
                const active = online && !!definition.isActive?.(device);
                return (
                  <li key={device.id}>
                    <ButtonBase onClick={() => onOpenDevice(device.id)} aria-label={t('openFullView', { name: device.name })}
                      sx={{ width: '100%', justifyContent: 'flex-start', gap: 1.5, px: 1.5, py: 1, minHeight: 56, borderRadius: 2,
                        border: 1, borderColor: 'divider', textAlign: 'left', '&:hover': { borderColor: 'primary.main', bgcolor: 'action.hover' } }}>
                      <DeviceIcon active={active}>{definition.icon(device, online)}</DeviceIcon>
                      <Box sx={{ flex: 1, minWidth: 0 }}>
                        <Typography noWrap fontWeight={500}>{device.name}</Typography>
                        <Typography variant="body2" color="text.secondary" noWrap>{localized(kindLabelOf(definition, device))}</Typography>
                      </Box>
                      {!online && <Chip size="small" variant="outlined" label={t('offline')} />}
                      <ChevronRight sx={{ color: 'text.secondary' }} />
                    </ButtonBase>
                  </li>
                );
              })}
            </Stack>
          )}
        </Card>
      </Box>
    </Box>
  );
}
