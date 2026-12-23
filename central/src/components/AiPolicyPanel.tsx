import ExpandMore from '@mui/icons-material/ExpandMore';
import RestartAlt from '@mui/icons-material/RestartAlt';
import Search from '@mui/icons-material/Search';
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Card, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, FormControlLabel, InputAdornment, MenuItem, Snackbar, Stack, Switch, TextField, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useI18n, useMessages } from '@george-home/shared-ui';
import { aiMessages, type AiKey } from '../aiMessages';
import type { AiFunction, AiLevel, AiPolicyInput, AiPolicyOverview, AiStopped, CentralApi } from '../data/api';

/** One scale per function: what an AI may do with it, from nothing to everything. */
type Step = 'none' | 'see' | 'confirm' | 'free';
type Device = AiPolicyOverview['devices'][number];
type Kind = 'main' | 'setting' | 'reading';
/** A function, or a camera's picture, as one row of the scale; `lenses`: the same function on a camera's other lenses
 * (set together: a camera with two lenses is one camera for an AI). */
type Row = { channel: number; channelName?: string | null; item: AiFunction; kind: Kind; picture: boolean; lenses?: Row[] };
const LENS_WIDE = ['camera', 'ptz'];

const STEPS: Step[] = ['none', 'see', 'confirm', 'free'];
const COLOR: Record<Step, string> = { none: 'error.main', see: 'info.main', confirm: 'warning.main', free: 'success.main' };
const READ_ONLY = ['sensor', 'power_meter', 'event'];
const MIN_HIDDEN = 4;  // fewer settings than this are shown at once, not behind "more"

const canWrite = (row: Row) => !row.picture && row.item.writable && !READ_ONLY.includes(row.item.type.split(':')[0]);
const canRead = (row: Row) => row.picture || row.item.type.split(':')[0] !== 'button';  // a button has no state
/** The steps a row offers: a reading only none/see, a button none/confirm/free. */
const steps = (row: Row): Step[] => (!canWrite(row) ? ['none', 'see'] : !canRead(row) ? ['none', 'confirm', 'free'] : STEPS);

function stepOf(read: AiLevel | undefined, write: AiLevel | undefined, row: Row): Step {
  if (row.picture) return read === 'allow' ? 'see' : 'none';
  if (canRead(row) && read !== 'allow') return 'none';
  if (!canWrite(row)) return 'see';
  return write === 'allow' ? 'free' : write === 'confirm' ? 'confirm' : canRead(row) ? 'see' : 'none';
}
const current = (row: Row) => (row.picture ? stepOf(row.item.picture ?? 'deny', undefined, row) : stepOf(row.item.read, row.item.write, row));
const own = (row: Row) => (row.picture ? !!row.item.own_picture : row.item.own_write || row.item.own_read);

/** The step as the levels the central keeps: (reading, switching). */
function levelsOf(step: Step, row: Row): Pick<AiPolicyInput, 'read' | 'write'> {
  if (row.picture) return { read: step === 'see' ? 'allow' : 'deny' };
  const read: AiLevel = step === 'none' ? 'deny' : 'allow';
  const write: AiLevel = step === 'free' ? 'allow' : step === 'confirm' ? 'confirm' : 'deny';
  return { ...(canRead(row) ? { read } : {}), ...(canWrite(row) ? { write } : {}) };
}

function rows(device: Device): Row[] {
  const all = device.channels.flatMap(channel => channel.functions.flatMap(item => {
    const base = { channel: channel.index, channelName: channel.name, item };
    const kind: Kind = READ_ONLY.includes(item.type.split(':')[0]) || !item.writable ? 'reading' : item.category === 'main' ? 'main' : 'setting';
    const found: Row[] = [{ ...base, kind, picture: false }];
    if (item.picture) found.push({ ...base, kind: 'main', picture: true });
    return found;
  }));
  // A camera's lenses: its camera, picture and movement once, for every lens.
  const merged: Row[] = [];
  for (const row of all) {
    if (!LENS_WIDE.includes(row.item.type)) { merged.push(row); continue; }
    const first = merged.find(other => other.item.type === row.item.type && other.picture === row.picture);
    if (first) first.lenses = [...(first.lenses ?? []), row];
    else merged.push({ ...row });
  }
  return merged;
}
/** The row and its other lenses: what a choice is written to. */
const targets = (row: Row): Row[] => [row, ...(row.lenses ?? [])];

function Dot({ step }: { step: Step }) {
  return <Box component="span" sx={{ display: 'inline-block', width: 10, height: 10, borderRadius: '50%', bgcolor: COLOR[step], flexShrink: 0 }} />;
}

/** The scale's buttons, the chosen one in its colour; each with what it means. */
function StepPicker({ value, offered, mixed, label, protectedDevice, onPick }: {
  value: Step | null; offered: Step[]; mixed?: boolean; label: string; protectedDevice?: boolean; onPick: (step: Step) => void;
}) {
  const t = useMessages(aiMessages);
  return (
    <Stack direction="row" alignItems="center" gap={1} flexWrap="wrap">
      <ToggleButtonGroup size="small" exclusive value={value} aria-label={label} onChange={(_, next: Step | null) => next && onPick(next)}>
        {offered.map(step => (
          <ToggleButton key={step} value={step} disabled={step === 'free' && protectedDevice} title={t((step === 'see' && !offered.includes('free') && !offered.includes('confirm') ? 'stepMeans_see_plain' : `stepMeans_${step}`) as AiKey)}
            sx={{ textTransform: 'none', px: 1.25, py: 0.4, '&.Mui-selected': { bgcolor: COLOR[step], color: 'common.black', '&:hover': { bgcolor: COLOR[step], opacity: 0.85 } } }}>
            {t((step === 'see' && !offered.includes('free') && !offered.includes('confirm') ? 'step_see_plain' : `step_${step}`) as AiKey)}
          </ToggleButton>
        ))}
      </ToggleButtonGroup>
      {mixed && <Typography variant="caption" color="text.secondary">{t('mixed')}</Typography>}
    </Stack>
  );
}

/** Admins: what an AI may do with each device; what is to decide first (a plug with nothing told about it). */
export function AiPolicyPanel({ api, stopped }: { api: CentralApi; stopped: AiStopped }) {
  const t = useMessages(aiMessages);
  const { language } = useI18n();
  const [data, setData] = useState<AiPolicyOverview>();
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [query, setQuery] = useState('');
  const [safety, setSafety] = useState<{ inputs: AiPolicyInput[]; name: string }>();
  const [opened, setOpened] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [resetting, setResetting] = useState<Device>();

  const load = useCallback(() => {
    api.getAiPolicy?.().then(setData, reason => setError(reason instanceof Error ? reason.message : String(reason)));
  }, [api]);
  useEffect(load, [load]);

  const label = (row: Row) => (row.picture ? t('picture')
    : row.item.label ?? (`cap_${row.item.type.split(':')[0]}` in aiMessages.hu ? t(`cap_${row.item.type.split(':')[0]}` as AiKey) : row.item.type));
  const reason = (item: AiFunction) => (item.reason && `reason_${item.reason}` in aiMessages.hu ? t(`reason_${item.reason}` as AiKey) : '');
  const toggle = (key: string) => setOpened(now => { const next = new Set(now); if (next.has(key)) next.delete(key); else next.add(key); return next; });

  /** What a device is found by: its name, its maker / driver, its controller. */
  const where = (device: Device) => [device.name, device.driver ?? '', device.driver_name?.en ?? '', device.driver_name?.hu ?? '',
    device.controller_name ?? ''];
  const subtitle = (device: Device) => [device.driver_name ? device.driver_name[language === 'en' ? 'en' : 'hu'] : null,
    device.controller_name].filter(Boolean).join(' · ');
  const listed = useMemo(() => (data?.devices ?? []).map(device => ({ device, rows: rows(device) })), [data]);
  const unset = listed.flatMap(({ device }) => device.channels.flatMap(channel => channel.functions
    .filter(item => item.general && item.unset).map(item => ({ device, channel, item }))));
  const shown = listed.filter(({ device, rows: found }) => {
    if (query.trim() && !where(device).some(text => text.toLowerCase().includes(query.trim().toLowerCase()))) return false;
    if (!query.trim() && !found.some(row => row.kind !== 'reading')) return false;  // readings only: summed up below
    return true;
  });
  const readingsOnly = listed.filter(entry => !entry.rows.some(row => row.kind !== 'reading')).length;

  async function saveAll(inputs: AiPolicyInput[]) {
    if (!api.setAiPolicy || !inputs.length) return;
    setBusy(true);
    try {
      for (const input of inputs) await api.setAiPolicy(input);
      setNotice(t('saved'));
    } catch (reason) {
      setError(t('failed', { error: reason instanceof Error ? reason.message : String(reason) }));
    } finally {
      setBusy(false);
      load();
    }
  }

  const inputFor = (device: Device, row: Row, values: Pick<AiPolicyInput, 'read' | 'write'>): AiPolicyInput => ({
    target: device.controller, device_id: device.device_id, channel: row.channel,
    capability: row.item.capability + (row.picture ? ':picture' : ''), ...values });

  function choose(device: Device, chosen: Row[], step: Step) {
    const inputs = chosen.flatMap(targets).filter(row => steps(row).includes(step)).map(row => inputFor(device, row, levelsOf(step, row)));
    const risky = step === 'free' && chosen.some(row => row.item.safety && canWrite(row));
    if (risky) return setSafety({ inputs: inputs.map(input => ({ ...input, allow_safety: true })), name: device.name });
    void saveAll(inputs);
  }
  const reset = (device: Device, chosen: Row[]) => void saveAll(chosen.map(row => inputFor(device, row,
    row.picture ? { read: 'default' } : { ...(canRead(row) ? { read: 'default' } : {}), ...(canWrite(row) ? { write: 'default' } : {}) })));

  if (!api.getAiPolicy) return null;
  return (
    <Stack gap={2}>
      <Typography color="text.secondary">{t('introShort')}</Typography>
      <Stack direction="row" gap={2} flexWrap="wrap" aria-label={t('legend')}>
        {STEPS.map(step => (
          <Stack key={step} direction="row" gap={0.75} alignItems="center">
            <Dot step={step} /><Typography variant="body2"><b>{t(`step_${step}` as AiKey)}</b> – {t(`stepMeans_${step}` as AiKey)}</Typography>
          </Stack>
        ))}
      </Stack>
      {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
      {data?.options && api.setAiOptions && (
        <Card variant="outlined" sx={{ p: 2 }} data-testid="ai-option-propose">
          <FormControlLabel label={<Box><Typography>{t('optionPropose')}</Typography>
            <Typography variant="body2" color="text.secondary">{t('optionProposeHint')}</Typography></Box>}
            control={<Switch checked={data.options.propose} onChange={event => {
              const propose = event.target.checked;
              api.setAiOptions!({ propose }).then(found => setData(current => (current ? { ...current, options: found.options } : current)),
                reason => setError(reason instanceof Error ? reason.message : String(reason)));
            }} />} />
        </Card>
      )}
      {stopped === 'everyone' && (
        <Alert severity="warning" action={api.setAiStop && <Button color="inherit" size="small"
          onClick={() => void api.setAiStop!(false, true).then(load)}>{t('resumeAll')}</Button>}>{t('stoppedAll')}</Alert>
      )}
      {unset.length > 0 && (
        <Card variant="outlined" sx={{ p: 2, borderColor: 'warning.main' }} data-testid="ai-todo">
          <Typography fontWeight={600} mb={0.5}>{t('todoTitle', { count: unset.length })}</Typography>
          <Typography variant="body2" color="text.secondary" mb={1.5}>{t('pluggedHelp')}</Typography>
          <Stack gap={1.25}>
            {unset.map(({ device, channel, item }) => (
              <Stack key={`${device.device_id}/${channel.index}`} direction={{ xs: 'column', sm: 'row' }} gap={1} alignItems={{ sm: 'center' }}
                role="group" aria-label={device.channels.length > 1 && channel.name ? `${device.name} · ${channel.name}` : device.name}>
                <Typography sx={{ flex: 1 }}>{device.name}{device.channels.length > 1 && channel.name ? ` · ${channel.name}` : ''}</Typography>
                <TextField select size="small" label={t('plugged')} value={item.plugged ?? ''} sx={{ minWidth: 280 }}
                  onChange={event => void saveAll([{ target: device.controller, device_id: device.device_id, channel: channel.index,
                    capability: null, plugged: event.target.value || 'default' }])}>
                  <MenuItem value=""><em>{t('pluggedUnset')}</em></MenuItem>
                  {(data?.plugged ?? []).map(kind => <MenuItem key={kind} value={kind}>{t(`plugged_${kind}` as AiKey)}</MenuItem>)}
                </TextField>
              </Stack>
            ))}
          </Stack>
        </Card>
      )}
      <Stack direction={{ xs: 'column', md: 'row' }} gap={1.5} alignItems={{ md: 'center' }}>
        <TextField size="small" placeholder={t('search')} value={query} onChange={event => setQuery(event.target.value)}
          inputProps={{ 'aria-label': t('search') }} sx={{ flex: 1 }}
          InputProps={{ startAdornment: <InputAdornment position="start"><Search fontSize="small" /></InputAdornment> }} />
        {api.setAiStop && stopped !== 'everyone' && (
          <Button color="error" variant="outlined" onClick={() => void api.setAiStop!(true, true).then(load)}>{t('stopAll')}</Button>
        )}
      </Stack>
      {!data && <CircularProgress size={24} />}
      {data && !shown.length && <Typography color="text.secondary">{t('empty')}</Typography>}
      <Box>
        {shown.map(({ device, rows: all }) => {
          const key = `${device.controller}/${device.device_id}`;
          const counts = STEPS.map(step => [step, all.filter(row => current(row) === step).length] as const).filter(([, count]) => count);
          // "More settings" only when there are main functions above it and enough to hide (else everything shows).
          const mainRows = all.filter(row => row.kind === 'main');
          const collapse = mainRows.length > 0 && all.length - mainRows.length >= MIN_HIDDEN;
          const more = collapse ? all.filter(row => row.kind !== 'main') : [];
          const open = opened.has(key);
          const line = (row: Row) => (
            <Box key={`${row.channel}/${row.item.capability}/${row.picture}`} data-testid="ai-policy-function"
              sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr auto' }, gap: 1, alignItems: 'center', py: 0.75 }}>
              <Box sx={{ minWidth: 0 }}>
                <Typography>{label(row)}{!row.lenses && device.channels.length > 1 && row.channelName && row.channelName !== label(row) ? ` · ${row.channelName}` : ''}</Typography>
                <Typography variant="caption" color="text.secondary">
                  {[row.lenses ? t('allLenses', { count: row.lenses.length + 1 }) : '', row.picture ? t('pictureHelp') : reason(row.item),
                    !row.picture && canWrite(row) && row.item.off && row.item.off !== row.item.write ? t('offAllowed', { level: t(row.item.off) }) : '']
                    .filter(Boolean).join(' · ')}
                </Typography>
              </Box>
              <StepPicker value={new Set(targets(row).map(current)).size === 1 ? current(row) : null}
                mixed={new Set(targets(row).map(current)).size > 1} offered={steps(row)} label={label(row)} protectedDevice={device.protected}
                onPick={step => choose(device, [row], step)} />
            </Box>
          );
          return (
            <Accordion key={key} disableGutters data-testid="ai-policy-device" component="section" aria-label={device.name}
              sx={{ '&:before': { display: 'none' }, mb: 1, borderRadius: 2, overflow: 'hidden' }}>
              <AccordionSummary expandIcon={<ExpandMore />}>
                <Stack direction={{ xs: 'column', sm: 'row' }} gap={1} alignItems={{ sm: 'center' }} sx={{ flex: 1, minWidth: 0, pr: 1 }}>
                  <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Typography fontWeight={600} noWrap>{device.name}</Typography>
                    {subtitle(device) && <Typography variant="caption" color="text.secondary" noWrap component="div">{subtitle(device)}</Typography>}
                  </Box>
                  <Stack direction="row" gap={0.75} flexWrap="wrap" alignItems="center">
                    {all.some(row => row.item.unset) && <Chip size="small" color="warning" label={t('filterUnset')} />}
                    {device.protected && <Chip size="small" variant="outlined" label={t('protected')} />}
                    {counts.map(([step, count]) => (
                      <Chip key={step} size="small" variant="outlined" icon={<Box sx={{ pl: 1, display: 'flex' }}><Dot step={step} /></Box>}
                        label={`${count} ${t((step === 'see' ? 'step_see_plain' : `step_${step}`) as AiKey).toLowerCase()}`} />
                    ))}
                  </Stack>
                </Stack>
              </AccordionSummary>
              <AccordionDetails sx={{ pt: 0 }}>
                {device.protected && <Typography variant="body2" color="text.secondary" mb={1}>{t('protectedHelp')}</Typography>}
                {device.channels.flatMap(channel => channel.functions.filter(item => item.general).map(item => (
                  <TextField key={`plugged-${channel.index}`} select size="small" sx={{ maxWidth: 360, my: 1 }} fullWidth
                    label={device.channels.length > 1 && channel.name ? `${t('plugged')} – ${channel.name}` : t('plugged')}
                    value={item.plugged ?? ''} onChange={event => void saveAll([{ target: device.controller, device_id: device.device_id,
                      channel: channel.index, capability: null, plugged: event.target.value || 'default' }])}>
                    <MenuItem value=""><em>{t('pluggedUnset')}</em></MenuItem>
                    {(data?.plugged ?? []).map(kind => <MenuItem key={kind} value={kind}>{t(`plugged_${kind}` as AiKey)}</MenuItem>)}
                  </TextField>
                )))}
                {(collapse ? mainRows : all).map(line)}
                {more.length > 0 && (
                  <Box sx={{ borderTop: 1, borderColor: 'divider', mt: 1, pt: 0.5 }}>
                    <Button size="small" onClick={() => toggle(key)} data-testid="ai-more">
                      {open ? t('lessAll') : t('moreSettings', { count: more.length })}
                    </Button>
                    {open && more.map(line)}
                  </Box>
                )}
                {all.flatMap(targets).some(own) && (
                  <Button size="small" startIcon={<RestartAlt />} disabled={busy} sx={{ mt: 1 }} color="inherit"
                    onClick={() => setResetting(device)}>{t('resetDevice')}</Button>
                )}
              </AccordionDetails>
            </Accordion>
          );
        })}
      </Box>
      {readingsOnly > 0 && <Typography variant="body2" color="text.secondary">{t('readingsOnly', { count: readingsOnly })}</Typography>}
      <Dialog open={!!safety} onClose={() => setSafety(undefined)}>
        <DialogTitle>{t('safetyTitle')}</DialogTitle>
        <DialogContent><DialogContentText>{t('safetyText', { name: safety?.name ?? '' })}</DialogContentText></DialogContent>
        <DialogActions>
          <Button onClick={() => setSafety(undefined)}>{t('cancel')}</Button>
          <Button color="error" variant="contained" onClick={() => { if (safety) void saveAll(safety.inputs); setSafety(undefined); }}>{t('safetyConfirm')}</Button>
        </DialogActions>
      </Dialog>
      <Dialog open={!!resetting} onClose={() => setResetting(undefined)}>
        <DialogTitle>{t('resetTitle', { name: resetting?.name ?? '' })}</DialogTitle>
        <DialogContent><DialogContentText>{t('resetText')}</DialogContentText></DialogContent>
        <DialogActions>
          <Button onClick={() => setResetting(undefined)}>{t('cancel')}</Button>
          <Button variant="contained" onClick={() => {
            const device = resetting;
            setResetting(undefined);
            if (device) reset(device, rows(device).flatMap(targets).filter(own));
          }}>{t('resetConfirm')}</Button>
        </DialogActions>
      </Dialog>
      <Snackbar open={!!notice} autoHideDuration={2500} onClose={() => setNotice('')} message={notice} />
    </Stack>
  );
}
