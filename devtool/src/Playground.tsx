/**
 * A driver folder running in the browser's Python on its own mock, with the app's own tiles: the editor (#/editor)
 * and the live preview of a folder on the disk (#/local) both show this. A command goes through the driver (catalogue check,
 * protocol message to the mock) and the state is read back from the driver: the log shows the messages it sent.
 * New files (a saved file in the live preview) reload the driver; the simulated device keeps its state.
 */
import { Alert, Box, Button, Chip, Dialog, Link, MenuItem, Stack, Tab, Tabs, TextField, Typography } from '@mui/material';
import CheckCircleOutline from '@mui/icons-material/CheckCircleOutline';
import ErrorOutline from '@mui/icons-material/ErrorOutline';
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import {
  catalog, ControllerCard, DeviceFullView, driverModelName, provideDriverStrings, DeviceWidget, genericDefinition, resolveDefinition,
  translateDevices, useI18n, useMessages, WidgetCell, withCapabilityViews,
  type AnyDeviceDefinition, type Device, type StringsFile, type DeviceCommand, type DeviceV1, type DeviceViewProps, type Localized, type WidgetSize,
} from '@george-home/shared-ui';
import { registry } from '../../central/src/registry';
import { explainRefusal } from './explain';
import { devtoolMessages } from './messages';
import { ProblemAlert } from './ProblemAlert';
import type { Files, PythonRuntime, ReportedDevice } from './python';

interface Target { channel: number; capability: string; instance: number; command: Record<string, unknown> }

const channelsOf = (device: Device) => (device as unknown as DeviceV1).channels;

/**
 * What the driver reported, as the app's device. Of several channels, each is named by its label in models.json
 * ("L1"), else by its number ("2. csatorna"), so the rows on the tile can be told apart; a single channel gets no name
 * of its own, as in the app: its tile row says the channel's label, else the feature's own name ("Timer"), not the
 * device's (the owner's choice, DT-H7).
 */
function toDevice(reported: ReportedDevice, name: string, numbered: (index: number) => string, language: string): Device {
  const device = untranslated(reported, driverModelName(reported.driver, name, language), numbered);
  // The driver's own English words (its channels' and features' labels) in the UI's language, as the app does with
  // the state it receives (translateDevices), from the folder's strings.hu.json (provideDriverStrings).
  return (translateDevices({ edges: [{ devices: [device] }] }, language) as { edges: { devices: Device[] }[] }).edges[0].devices[0];
}

function untranslated(reported: ReportedDevice, name: string, numbered: (index: number) => string): Device {
  const several = reported.channels.length > 1;
  const channels = reported.channels.map(channel => ({
    ...channel, ...(channel.name ? { name: channel.name } : several ? { name: channel.label ?? numbered(channel.index) } : {}),
  }));
  const items = channels.flatMap(channel => channel.capabilities);
  const on = items.map(item => (item.state as Record<string, unknown>)?.on).find(value => typeof value === 'boolean');
  const lamp = items.some(item => item.type === 'light');
  return { id: reported.id, name, kind: lamp ? 'lamp' : 'switch', driver: reported.driver, online: reported.online ?? true,
    ...(typeof on === 'boolean' ? { on } : {}), channels } as unknown as Device;
}

/** Which capability a command from the widgets is meant for, as the driver takes it ({"set"} or {"action"}). */
function resolve(device: Device, command: DeviceCommand): Target | null {
  const { action, params } = command as { action?: string; params?: Record<string, unknown> };
  const channels = channelsOf(device);
  if (action === 'capability' && params) {
    return { channel: Number(params.channel), capability: String(params.capability), instance: Number(params.instance ?? 1),
      command: params.action ? { action: params.action, args: params.args ?? {} } : { set: params.set ?? {} } };
  }
  if (typeof (command as { on?: unknown }).on === 'boolean') {
    for (const channel of channels) {
      const item = channel.capabilities.find(each => 'on' in each.state);
      if (item) return { channel: channel.index, capability: item.type, instance: item.instance ?? 1, command: { set: { on: (command as { on: boolean }).on } } };
    }
  }
  // An action comes without its address from the widgets: the first capability that has it.
  for (const channel of channels) {
    const item = channel.capabilities.find(each => action && catalog.capabilities[each.type.split(':')[0]]?.actions?.[action]);
    if (item && action) return { channel: channel.index, capability: item.type, instance: item.instance ?? 1, command: { action, args: params ?? {} } };
  }
  return null;
}

/** The app's definition for the device; one with no package of its own gets the shared capability views. */
function definitionOf(device: Device, kindLabel: Localized): AnyDeviceDefinition {
  const found = resolveDefinition(registry, device);
  // The app names the kind by the driver's strings (drivers bundled with it); a new one is not: its own name here.
  if (found !== genericDefinition) return { ...found, kindLabel } as AnyDeviceDefinition;
  // A medium tile shows one main control per channel (DeviceCapabilityView): a channel with more, or many
  // features in all, starts on the large one, so every main feature is seen on the tile.
  const channels = channelsOf(device);
  const count = channels.reduce((sum, channel) => sum + channel.capabilities.length, 0);
  const crowded = channels.some(channel => channel.capabilities.filter(item => (item.category ?? 'main') === 'main').length > 1);
  return { ...withCapabilityViews(genericDefinition), kindLabel, defaultSize: crowded || count > 2 ? 'large' : 'medium' };
}

/** The order a contributor reads the folder in: the descriptions, then the code from the protocol up. */
export const ORDER = ['manifest.json', 'models.json', 'protocol.py', 'connection.py', 'driver.py', 'mock.py', 'fixtures/state.json',
  'strings.hu.json', 'diagnostics.py', '__main__.py', '__init__.py', 'NOTES.md'];

export interface PythonFailure { summary: string; file?: string; line?: number; trace: string }

/** A Python exception from Pyodide -> its last line, and the driver file and line it came from. */
export function pythonFailure(error: unknown, driverId: string): PythonFailure {
  const trace = error instanceof Error ? error.message : String(error);
  const lines = trace.trim().split('\n');
  const places = [...trace.matchAll(new RegExp(`File "[^"]*/drivers/${driverId}/([^"]+)", line (\\d+)`, 'g'))];
  const last = places[places.length - 1];
  // A syntax error names its place without a traceback frame of the driver's own.
  const syntax = trace.match(new RegExp(`File "[^"]*/drivers/${driverId}/([^"]+)", line (\\d+)\\n[\\s\\S]*SyntaxError`));
  const place = syntax ?? last;
  return { summary: lines[lines.length - 1], trace, ...(place ? { file: place[1], line: Number(place[2]) } : {}) };
}

/** The folder's descriptions -> the first broken rule, or null; a file that is not JSON is named. */
export function checkFolder(python: PythonRuntime, files: Files): string | null {
  const parsed: Record<string, unknown> = {};
  for (const name of ['manifest.json', 'models.json']) {
    if (!(name in files)) return `${name}: missing`;
    try {
      parsed[name] = JSON.parse(files[name]);
    } catch (error) {
      return `${name}: not JSON (${(error as Error).message})`;
    }
  }
  return python.validate(parsed['manifest.json'], parsed['models.json']);
}

export function vscodeLink(folder: string, file: string, line?: number) {
  return `vscode://file/${folder.replace(/\\/g, '/').replace(/\/$/, '')}/${file}${line ? `:${line}` : ''}`;
}

/** The folder's paths in reading order (ORDER first, then the rest by name). */
export function orderedPaths(files: Files) {
  return [...ORDER.filter(path => path in files), ...Object.keys(files).filter(path => !ORDER.includes(path)).sort()];
}

export interface LogLine { text: string; ok: boolean }

export interface DriverRun {
  /** The first broken rule of the descriptions, or null. */
  problem: string | null;
  failure: PythonFailure | null;
  device: Device | null;
  definition: AnyDeviceDefinition | null;
  view: DeviceViewProps | null;
  log: LogLine[];
  /** Back to the mock's starting state (only with keepState). */
  reset: () => void;
}

/**
 * The driver folder running on its mock: every new `files` (a saved file) reloads it; with keepState the simulated
 * device keeps its state. A command from the tiles goes through the driver; the log shows the protocol messages.
 */
export function useDriverRun({ python, driverId, files, name, kindLabel, keepState = false, model }: {
  python: PythonRuntime; driverId: string; files: Files; name: string; kindLabel: Localized; keepState?: boolean;
  /** The models.json model simulated (its name), as a controller adds it; the mock's own device without it. */
  model?: string;
}): DriverRun {
  const t = useMessages(devtoolMessages);
  const { language } = useI18n();
  const problem = useMemo(() => checkFolder(python, files), [python, files]);
  // The app's views take a driver's words (name, value names, error texts) from its strings.hu.json: this one is not
  // built in, so its own file is given to them.
  useMemo(() => {
    let strings: StringsFile | null = null;
    try { strings = JSON.parse(files['strings.hu.json']) as StringsFile; } catch { /* the problems tab says so */ }
    provideDriverStrings(driverId, strings);
  }, [driverId, files]);
  const numbered = (index: number) => t('channelTitle', { number: index });
  const [device, setDevice] = useState<Device | null>(null);
  const [failure, setFailure] = useState<PythonFailure | null>(null);
  const [log, setLog] = useState<LogLine[]>([]);
  const [resets, setResets] = useState(0);
  const started = useRef(false);
  const startedModel = useRef<string | undefined>(undefined);

  useEffect(() => {
    if (problem !== null) return;
    try {
      // Another model is another device: it starts afresh.
      const same = started.current && startedModel.current === model;
      const report = python.start(driverId, files, keepState && same, model);
      startedModel.current = model;
      setDevice(toDevice(report.device, name, numbered, language));
      setFailure(null);
      started.current = true;
    } catch (error) {
      setFailure(pythonFailure(error, driverId));
    }
  }, [python, driverId, files, name, problem, keepState, resets, language, model]);

  const send = (command: DeviceCommand) => {
    if (!device) return;
    const target = resolve(device, command);
    if (!target) {
      setLog(lines => [{ text: `? ${JSON.stringify(command)}`, ok: false }, ...lines].slice(0, 50));
      return;
    }
    let answer;
    try {
      answer = python.command(target.channel, target.capability, target.instance, target.command);
    } catch (error) {
      setFailure(pythonFailure(error, driverId));
      return;
    }
    const label = `${target.capability}${target.instance > 1 ? `#${target.instance}` : ''} ${JSON.stringify(target.command)}`;
    const lines = answer.messages.map(message => ({ ok: true, text: `→ ${JSON.stringify(message)}` }));
    if (answer.ok) setDevice(toDevice(answer.device, name, numbered, language));
    const verdict = answer.ok ? { ok: true, text: `✓ ${label} · ${t('accepted')}` }
      : { ok: false, text: `✗ ${label} · ${t('refused')}: ${explainRefusal(t, answer.error)} (${answer.detail})` };
    // The verdict on top (the newest line): a device that answers with many messages must not push it out.
    setLog(current => [verdict, ...lines.reverse(), ...current].slice(0, 50));
  };

  const definition = device ? definitionOf(device, kindLabel) : null;
  // A camera's pictures come from the driver itself (its snapshot on the simulated camera).
  const camera = device && channelsOf(device).some(channel => channel.capabilities.some(item => item.type === 'camera')) ? {
    snapshot: async () => python.snapshot(),
    events: async () => python.eventPictures(),
    eventPicture: async (id: string) => python.eventPicture(id),
  } : undefined;
  const view: DeviceViewProps | null = device ? { device, online: device.online !== false, pending: false, send, camera } : null;
  const reset = () => { started.current = false; setLog([]); setResets(value => value + 1); };
  return { problem, failure, device, definition, view, log, reset };
}

/** The simulated device on a controller card, as the app shows it, with its full view in a dialog. */
export function DevicePreview({ run }: { run: DriverRun }) {
  const t = useMessages(devtoolMessages);
  const [size, setSize] = useState<WidgetSize | null>(null);
  const [open, setOpen] = useState(false);
  const { device, definition, view } = run;
  if (!device || !definition || !view) return null;
  return (
    <>
      <Box sx={{ '& > section': { mb: 0 }, opacity: run.failure || run.problem ? 0.5 : 1 }}>
        <ControllerCard title={t('simulatedController')} controllerId="sim-controller" online>
          <WidgetCell size={size ?? definition.defaultSize}>
            <DeviceWidget definition={definition} view={view} name={device.name} size={size ?? definition.defaultSize}
              onSizeChange={setSize} onOpen={() => setOpen(true)} />
          </WidgetCell>
        </ControllerCard>
      </Box>
      <Dialog fullScreen open={open} onClose={() => setOpen(false)}>
        <Box sx={{ p: { xs: 2, sm: 3 }, bgcolor: 'background.default', minHeight: '100%' }}>
          <DeviceFullView definition={definition} name={device.name} locationName={t('simulatedController')} view={view} onBack={() => setOpen(false)} />
        </Box>
      </Dialog>
    </>
  );
}

/** The commands and the protocol messages, newest first. */
export function LogLines({ log, height }: { log: LogLine[]; height?: number | string }) {
  const t = useMessages(devtoolMessages);
  return (
    <Box component="pre" sx={{ m: 0, p: 1.5, height, boxSizing: 'border-box', fontSize: 12, borderRadius: 1, bgcolor: 'action.hover',
      overflow: 'auto', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
      {log.length ? log.map((line, index) => (
        <Box key={index} component="span" sx={{ display: 'block', color: line.ok ? (line.text.startsWith('→') ? 'text.secondary' : 'text.primary') : 'error.main' }}>
          {line.text}
        </Box>
      )) : t('logEmpty')}
    </Box>
  );
}

/** The Python error: its last line, where it came from and the whole trace. */
export function FailureAlert({ failure, folder, action }: { failure: PythonFailure; folder?: string; action?: ReactNode }) {
  const t = useMessages(devtoolMessages);
  const where = (failure.file && failure.line) ? t('where', { file: failure.file, line: failure.line }) : null;
  return (
    <Alert severity="error" icon={<ErrorOutline />} action={action}>
      <Typography fontWeight={650}>{t('pythonError')}{where ? ` · ${where}` : ''}</Typography>
      <Typography variant="body2" sx={{ fontFamily: 'monospace' }}>{failure.summary}</Typography>
      {folder && failure.file && <Link href={vscodeLink(folder, failure.file, failure.line)} variant="body2">{t('openInVSCode')}</Link>}
      <Box component="details" sx={{ mt: 1 }}>
        <summary style={{ cursor: 'pointer' }}>{t('trace')}</summary>
        <Box component="pre" sx={{ m: 0, mt: 1, fontSize: 11.5, whiteSpace: 'pre-wrap' }}>{failure.trace}</Box>
      </Box>
    </Alert>
  );
}

/** The live preview of a folder on the disk (#/local): the device, the log and the files, one under the other. */
export function DriverPlayground({ python, driverId, files, name, kindLabel, folder, actions, keepState = false }: {
  python: PythonRuntime; driverId: string; files: Files; name: string; kindLabel: Localized;
  /** The folder on the disk (live preview): its files open in VSCode. */
  folder?: string;
  actions?: ReactNode;
  /** A reload keeps the simulated device's state (live preview). */
  keepState?: boolean;
}) {
  const t = useMessages(devtoolMessages);
  // Every model of models.json can be tried, as the controller's "simulated device" offers them.
  const models = useMemo(() => {
    try {
      return (JSON.parse(files['models.json']).models as { name?: unknown }[]).map(item => item.name).filter((item): item is string => typeof item === 'string');
    } catch {
      return [];
    }
  }, [files]);
  const [picked, setPicked] = useState<string | null>(null);
  const model = picked && models.includes(picked) ? picked : models[0];
  const run = useDriverRun({ python, driverId, files, name: model ?? name, kindLabel, keepState, model });
  const [file, setFile] = useState(ORDER[0]);
  const paths = orderedPaths(files);
  const shownFile = paths.includes(file) ? file : paths[0];

  return (
    <Stack gap={3}>
      {run.problem !== null && <ProblemAlert problem={run.problem} />}
      {run.failure && <FailureAlert failure={run.failure} folder={folder} />}
      {run.device && (
        <>
          <Stack direction={{ xs: 'column', sm: 'row' }} gap={2} alignItems={{ sm: 'center' }}>
            {models.length > 1 && (
              <TextField select size="small" label={t('modelPick')} value={model} sx={{ minWidth: 280 }}
                onChange={event => setPicked(event.target.value)}>
                {models.map(item => <MenuItem key={item} value={item}>{item}</MenuItem>)}
              </TextField>
            )}
            <Typography color="text.secondary">{t('simulatedHint')}</Typography>
          </Stack>
          <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '2fr 1fr' }, alignItems: 'start' }}>
            <DevicePreview run={run} />
            <Box sx={{ minWidth: 0 }}>
              <Stack direction="row" alignItems="center" mb={1}>
                <Typography variant="subtitle2" sx={{ flex: 1 }}>{t('log')}</Typography>
                {keepState && <Button size="small" onClick={run.reset}>{t('reset')}</Button>}
              </Stack>
              <LogLines log={run.log} height={160} />
              <Typography variant="caption" color="text.secondary" display="block" mt={1}>
                {t('pythonReady', { version: python.version, seconds: python.seconds.toFixed(1) })}
              </Typography>
            </Box>
          </Box>
        </>
      )}

      <Box sx={{ minWidth: 0 }}>
        <Stack direction="row" alignItems="center" gap={1} mb={0.5} flexWrap="wrap" useFlexGap>
          <Typography variant="subtitle1" fontWeight={650}>{t('files')}</Typography>
          {run.problem === null
            ? <Chip size="small" color="success" variant="outlined" icon={<CheckCircleOutline />} label={t('valid')} />
            : <Chip size="small" color="error" variant="outlined" icon={<ErrorOutline />} label={t('invalid')} />}
          <Box sx={{ flex: 1 }} />
          {actions}
        </Stack>
        <Typography variant="body2" color="text.secondary" mb={1}>{t('filesHint')}</Typography>
        <Tabs value={shownFile} onChange={(_, value: string) => setFile(value)} variant="scrollable" scrollButtons="auto"
          sx={{ borderBottom: 1, borderColor: 'divider', minHeight: 36, '& .MuiTab-root': { minHeight: 36, textTransform: 'none', fontFamily: 'monospace', fontSize: 12.5 } }}>
          {paths.map(path => <Tab key={path} value={path} label={path} />)}
        </Tabs>
        <Stack direction="row" alignItems="center" gap={1} mt={1}>
          <Typography variant="caption" color="text.secondary" sx={{ flex: 1 }}>drivers/{driverId}/{shownFile}</Typography>
          {folder && shownFile && <Link href={vscodeLink(folder, shownFile)} variant="caption">{t('openInVSCode')}</Link>}
        </Stack>
        <Box component="pre" sx={{ m: 0, p: 1.5, fontSize: 12, borderRadius: 1, bgcolor: 'action.hover', overflow: 'auto', maxHeight: 420 }}>
          {shownFile ? files[shownFile] : ''}
        </Box>
      </Box>
    </Stack>
  );
}
