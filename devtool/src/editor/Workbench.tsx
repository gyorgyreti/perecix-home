/**
 * The integration editor (#/editor): one screen with the driver's folder on the left, the open file in the middle,
 * the device running on its mock on the right and the console (log, problems, Python) at the bottom. A saved file
 * reloads the driver in the browser's Python; the simulated device keeps its state. It starts from a new
 * integration (its details and features in a dialog, the folder made by skeleton.py) or from a zip downloaded earlier.
 * On a phone it only shows (the folder, the device, the console), it does not edit.
 */
import {
  Alert, Badge, Box, Button, Card, CardActionArea, Chip, CircularProgress, Container, Dialog, DialogContent, DialogTitle,
  IconButton, List, ListItemButton, ListItemText, Stack, Step, StepLabel, Stepper, Tab, Tabs, ToggleButton, ToggleButtonGroup,
  Tooltip, Typography, useMediaQuery, useTheme,
} from '@mui/material';
import CheckCircleOutline from '@mui/icons-material/CheckCircleOutline';
import Close from '@mui/icons-material/Close';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import ErrorOutline from '@mui/icons-material/ErrorOutline';
import FactCheckOutlined from '@mui/icons-material/FactCheckOutlined';
import RemoveCircleOutline from '@mui/icons-material/RemoveCircleOutline';
import Download from '@mui/icons-material/Download';
import FolderZipOutlined from '@mui/icons-material/FolderZipOutlined';
import NoteAddOutlined from '@mui/icons-material/NoteAddOutlined';
import { useEffect, useMemo, useRef, useState, type ChangeEvent, type ReactNode } from 'react';
import { useMessages, type Localized } from '@george-home/shared-ui';
import { DEVICE_TYPES, emptyDraft, manifestOf, valueNames, modelsOf, type Draft } from '../draft';
import { devtoolMessages } from '../messages';
import { DevicePreview, FailureAlert, LogLines, orderedPaths, useDriverRun, type DriverRun, type PythonFailure } from '../Playground';
import { CodeEditor, type EditorProblem, type Reveal } from './CodeEditor';
import { layoutOf, parseModels, stringify, withCapability, withLayout, type Capability, type Selection } from './modelsDoc';
import { ModelsForm, Palette } from './ModelsForm';
import { forgetProject, keepProject, savedProjects } from './storage';

/** The last check: on which saved files, its results and when. */
interface Checked { files: Files; results: CheckResult[]; at: Date }
import { ProblemAlert } from '../ProblemAlert';
import { usePython, type CheckResult, type Files, type PythonRuntime } from '../python';
import { DetailsStep } from '../steps/DetailsStep';
import { FeaturesStep } from '../steps/FeaturesStep';

/** An integration in the editor; buffers: its unsaved changes (kept in the browser). */
interface Project { id: string; files: Files; buffers?: Files }

function save(name: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

/** The device's name (models.json) and kind (strings.hu.json, in English the manifest), as the app would show them. */
function describe(id: string, files: Files): { name: string; kind: Localized } {
  let name = id;
  let kind: Localized = { hu: id, en: id };
  try {
    name = JSON.parse(files['models.json']).models[0].name ?? id;
  } catch { /* the problems tab names the broken file */ }
  try {
    const label = JSON.parse(files['strings.hu.json']).name;
    if (label) kind = { hu: label, en: JSON.parse(files['manifest.json']).name ?? id };
  } catch { /* optional */ }
  return { name, kind };
}

/** The id in a manifest's text: undefined while it is not JSON (being typed), null when it has none. */
function idOf(text: string): string | null | undefined {
  try {
    const value = JSON.parse(text);
    return value && typeof value === 'object' && typeof value.id === 'string' ? value.id : null;
  } catch {
    return undefined;
  }
}

/** The file a description problem is about: schema.py's words start with it ("models.json model 1: …"). */
const problemFile = (problem: string | null, files: Files) =>
  problem ? Object.keys(files).find(path => problem.startsWith(`${path}:`) || problem.startsWith(`${path} `)) ?? null : null;

// ---------------------------------------------------------------------------------------------------------------
// Starting: a new integration or a zip

function NewDriverDialog({ python, open, onClose, onCreate }: {
  python: PythonRuntime; open: boolean; onClose: () => void; onCreate: (project: Project) => void;
}) {
  const t = useMessages(devtoolMessages);
  const [step, setStep] = useState(0);
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [problem, setProblem] = useState<string | null>(null);
  const create = () => {
    const manifest = manifestOf(draft);
    const models = modelsOf(draft);
    const found = python.validate(manifest, models);
    setProblem(found);
    if (found !== null) return;
    onCreate({ id: manifest.id, files: python.makeFolder(manifest, models, describeType(draft),
      { value_names: valueNames(draft), example_channels: draft.dynamic ? draft.channels : undefined }) });
    setStep(0);
    setDraft(emptyDraft);
  };
  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle sx={{ pr: 6 }}>
        {t('newDriver')}
        <IconButton aria-label={t('close')} onClick={onClose} sx={{ position: 'absolute', right: 8, top: 8 }}><Close /></IconButton>
      </DialogTitle>
      <DialogContent>
        <Stepper activeStep={step} sx={{ mb: 3 }}>
          <Step><StepLabel>{t('stepDetails')}</StepLabel></Step>
          <Step><StepLabel>{t('stepFeatures')}</StepLabel></Step>
        </Stepper>
        {step === 0 && <DetailsStep draft={draft} onChange={setDraft} onNext={() => setStep(1)} />}
        {step === 1 && <FeaturesStep draft={draft} onChange={setDraft} onBack={() => setStep(0)} onNext={create} nextLabel={t('create')} />}
        {problem !== null && <Box mt={2}><ProblemAlert problem={problem} /></Box>}
      </DialogContent>
    </Dialog>
  );
}

/** The kind's Hungarian word for the skeleton's strings.hu.json (the details step's type). */
const describeType = (draft: Draft) => DEVICE_TYPES.find(item => item.id === draft.type)?.label.hu ?? 'Eszköz';

function useZipPicker(python: PythonRuntime | null, onOpen: (project: Project) => void) {
  const t = useMessages(devtoolMessages);
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const picked = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file || !python) return;
    const opened = python.unzip(await file.arrayBuffer());
    if ('error' in opened) {
      setError(opened.error === 'not_zip' ? t('zipNotZip') : opened.error === 'no_manifest' ? t('zipNoManifest')
        : opened.error === 'no_id' ? t('zipNoId') : t('zipNotText', { file: opened.file ?? '?' }));
      return;
    }
    setError(null);
    onOpen(opened);
  };
  const element = <input ref={input} type="file" accept=".zip,application/zip" hidden onChange={picked} />;
  return { element, pick: () => input.current?.click(), error, clear: () => setError(null) };
}

function StartScreen({ python, onNew, onOpen }: { python: PythonRuntime; onNew: () => void; onOpen: (project: Project) => void }) {
  const t = useMessages(devtoolMessages);
  const zip = useZipPicker(python, onOpen);
  const [saved, setSaved] = useState(savedProjects);
  const card = (icon: React.ReactNode, title: string, hint: string, onClick: () => void) => (
    <Card variant="outlined">
      <CardActionArea onClick={onClick} sx={{ p: 3, height: '100%' }}>
        <Stack direction="row" gap={2} alignItems="flex-start">
          {icon}
          <Box>
            <Typography fontWeight={650}>{title}</Typography>
            <Typography variant="body2" color="text.secondary" mt={0.5}>{hint}</Typography>
          </Box>
        </Stack>
      </CardActionArea>
    </Card>
  );
  return (
    <Container maxWidth="md" sx={{ py: { xs: 3, sm: 6 } }}>
      <Typography variant="h4" component="h1">{t('editorTitle')}</Typography>
      <Typography color="text.secondary" mt={1} mb={4}>{t('editorHint')}</Typography>
      <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
        {card(<NoteAddOutlined color="primary" />, t('newDriver'), t('newDriverHint'), onNew)}
        {card(<FolderZipOutlined color="primary" />, t('openZip'), t('openZipHint'), zip.pick)}
      </Box>
      {zip.element}
      {zip.error && <Alert severity="error" sx={{ mt: 2 }} onClose={zip.clear}>{zip.error}</Alert>}
      {saved.length > 0 && (
        <Box mt={4}>
          <Typography variant="subtitle1" fontWeight={650}>{t('continueTitle')}</Typography>
          <Typography variant="body2" color="text.secondary" mb={1.5}>{t('continueHint')}</Typography>
          <Stack gap={1}>
            {saved.map(item => (
              <Card key={item.id} variant="outlined" sx={{ display: 'flex', alignItems: 'center' }}>
                <CardActionArea onClick={() => onOpen({ id: item.id, files: item.files, buffers: item.buffers })} sx={{ px: 2, py: 1.25 }}>
                  <Typography fontWeight={600}>{item.name}</Typography>
                  <Typography variant="body2" color="text.secondary">
                    <Box component="span" sx={{ fontFamily: 'monospace' }}>drivers/{item.id}/</Box>
                    {' · '}{t('keptAt', { time: new Date(item.savedAt).toLocaleString() })}
                    {Object.keys(item.buffers ?? {}).length ? ` · ${t('keptUnsaved')}` : ''}
                  </Typography>
                </CardActionArea>
                <Tooltip title={t('forget')}>
                  <IconButton aria-label={`${t('forget')}: ${item.name}`} sx={{ mx: 1 }}
                    onClick={() => { if (window.confirm(t('forgetConfirm', { name: item.name }))) { forgetProject(item.id); setSaved(savedProjects()); } }}>
                    <DeleteOutline fontSize="small" />
                  </IconButton>
                </Tooltip>
              </Card>
            ))}
          </Stack>
        </Box>
      )}
      <Typography variant="body2" color="text.secondary" mt={3}>
        {t('editorLocal')} <Box component="a" href="#/local" sx={{ color: 'primary.main' }}>#/local</Box>
      </Typography>
    </Container>
  );
}

// ---------------------------------------------------------------------------------------------------------------
// The editor's parts

function FileTree({ paths, active, dirty, errors, onOpen }: {
  paths: string[]; active: string | null; dirty: Set<string>; errors: Set<string>; onOpen: (path: string) => void;
}) {
  const t = useMessages(devtoolMessages);
  return (
    <Box sx={{ flex: 1, overflow: 'auto', minHeight: 0 }}>
      <Typography variant="overline" color="text.secondary" sx={{ px: 2, display: 'block', pt: 1 }}>{t('files')}</Typography>
      <List dense disablePadding>
        {paths.map(path => {
          const depth = path.split('/').length - 1;
          return (
            <ListItemButton key={path} selected={path === active} onClick={() => onOpen(path)} sx={{ pl: 2 + depth * 2, py: 0.25 }}>
              <ListItemText primary={path.split('/').pop()} secondary={depth ? path.split('/').slice(0, -1).join('/') + '/' : null}
                slotProps={{ primary: { sx: { fontFamily: 'monospace', fontSize: 13, fontWeight: path === active ? 650 : 400 } },
                  secondary: { sx: { fontFamily: 'monospace', fontSize: 11 } } }} />
              {dirty.has(path) && <Tooltip title={t('unsavedFile')}><Box sx={{ width: 8, height: 8, borderRadius: 4, bgcolor: 'text.secondary', ml: 1 }} /></Tooltip>}
              {errors.has(path) && <Chip size="small" color="error" variant="outlined" label={t('errorShort')} sx={{ ml: 1, height: 20, fontSize: 11 }} />}
            </ListItemButton>
          );
        })}
      </List>
    </Box>
  );
}

function FileEditor({ driverId, tabs, active, files, buffers, dirty, failure, reveal, toolbar, overlay, onSelect, onClose, onEdit, onSave, onProblems }: {
  driverId: string; tabs: string[]; active: string | null; files: Files; buffers: Files; dirty: Set<string>;
  failure: PythonFailure | null; reveal: Reveal | null;
  /** Over the open file (models.json: Form | JSON). */
  toolbar?: ReactNode;
  /** Shown instead of the code (the form); the code editor stays, hidden, so both edit the same text. */
  overlay?: ReactNode;
  onSelect: (path: string) => void; onClose: (path: string) => void; onEdit: (path: string, text: string) => void; onSave: () => void;
  onProblems: (problems: Record<string, EditorProblem[]>) => void;
}) {
  const t = useMessages(devtoolMessages);
  return (
    <Box sx={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0, minWidth: 0 }}>
      <Tabs value={active ?? false} onChange={(_, value: string) => onSelect(value)} variant="scrollable" scrollButtons="auto"
        sx={{ borderBottom: 1, borderColor: 'divider', minHeight: 36, flexShrink: 0,
          '& .MuiTab-root': { minHeight: 36, textTransform: 'none', fontFamily: 'monospace', fontSize: 12.5, pr: 0.5 } }}>
        {tabs.map(path => (
          <Tab key={path} value={path} iconPosition="end" label={`${path}${dirty.has(path) ? ' ●' : ''}`}
            icon={<Box component="span" role="button" aria-label={t('close')} onClick={event => { event.stopPropagation(); onClose(path); }}
              sx={{ display: 'inline-flex', ml: 0.5, borderRadius: 1, '&:hover': { bgcolor: 'action.hover' } }}><Close sx={{ fontSize: 15 }} /></Box>} />
        ))}
      </Tabs>
      {!active && <Typography color="text.secondary" sx={{ p: 3 }}>{t('noFileOpen')}</Typography>}
      {active && toolbar}
      {active && overlay}
      <Box sx={{ flex: 1, minHeight: 0, display: active && !overlay ? 'flex' : 'none', flexDirection: 'column' }}>
        <CodeEditor driverId={driverId} files={files} buffers={buffers} active={active} readOnly={false} failure={failure} reveal={reveal}
          onEdit={onEdit} onSave={onSave} onProblems={onProblems} />
      </Box>
    </Box>
  );
}

function PreviewPane({ run, python, editing }: { run: DriverRun; python: PythonRuntime; editing: boolean }) {
  const t = useMessages(devtoolMessages);
  return (
    <Box sx={{ flex: 1, overflow: 'auto', minHeight: 0, p: 2 }}>
      <Stack direction="row" alignItems="center" mb={1}>
        <Typography variant="overline" color="text.secondary" sx={{ flex: 1 }}>{t('preview')}</Typography>
        <Button size="small" onClick={run.reset}>{t('reset')}</Button>
      </Stack>
      {run.device ? <DevicePreview run={run} /> : <Typography variant="body2" color="text.secondary">{t('previewNone')}</Typography>}
      {editing && <Typography variant="caption" color="text.secondary" display="block" mt={2}>{t('reloadHint')}</Typography>}
      <Typography variant="caption" color="text.secondary" display="block" mt={0.5}>
        {t('pythonReady', { version: python.version, seconds: python.seconds.toFixed(1) })}
      </Typography>
    </Box>
  );
}

type ConsoleTab = 'log' | 'problems' | 'check';

/** The checks' names, in the order they run. */
const CHECKS: CheckResult['id'][] = ['files', 'strings', 'imports', 'mock', 'link'];

function CheckResults({ checked, stale, onRun }: { checked: Checked | null; stale: boolean; onRun: () => void }) {
  const t = useMessages(devtoolMessages);
  if (!checked) {
    return (
      <Stack direction="row" alignItems="center" gap={2} sx={{ p: 1 }}>
        <Typography variant="body2" color="text.secondary">{t('checkNone')}</Typography>
        <Button size="small" variant="outlined" onClick={onRun}>{t('check')}</Button>
      </Stack>
    );
  }
  const passed = checked.results.every(item => item.ok);
  return (
    <Stack gap={1}>
      {stale && <Alert severity="info" action={<Button color="inherit" size="small" onClick={onRun}>{t('checkAgain')}</Button>}>{t('checkStale')}</Alert>}
      {!stale && (passed
        ? <Alert severity="success">{t('checkPassed')}</Alert>
        : <Alert severity="error" action={<Button color="inherit" size="small" onClick={onRun}>{t('checkAgain')}</Button>}>{t('checkFailed')}</Alert>)}
      {CHECKS.map(id => {
        const item = checked.results.find(result => result.id === id);
        if (!item) return null;
        const icon = item.ok ? <CheckCircleOutline color="success" fontSize="small" />
          : item.skipped ? <RemoveCircleOutline color="disabled" fontSize="small" /> : <ErrorOutline color="error" fontSize="small" />;
        return (
          <Box key={id} sx={{ px: 1 }}>
            <Stack direction="row" gap={1} alignItems="center">
              {icon}
              <Typography variant="body2" fontWeight={600}>{t(`check.${id}`)}</Typography>
              <Typography variant="caption" color="text.secondary">
                {item.ok ? t('checkOk') : item.skipped ? t('checkSkipped') : t('checkProblems', { count: item.problems.length })}
              </Typography>
            </Stack>
            {item.problems.map((problem, index) => (
              <Typography key={index} variant="body2" color="error" sx={{ fontFamily: 'monospace', fontSize: 12, pl: 3.5, wordBreak: 'break-word' }}>{problem}</Typography>
            ))}
          </Box>
        );
      })}
      <Typography variant="caption" color="text.secondary" sx={{ px: 1 }}>{t('checkedAt', { time: checked.at.toLocaleTimeString() })}</Typography>
    </Stack>
  );
}

function Console({ run, editorProblems, tab, onTab, checked, stale, onCheck, onOpen }: {
  run: DriverRun; editorProblems: Record<string, EditorProblem[]>; tab: ConsoleTab; onTab: (tab: ConsoleTab) => void;
  checked: Checked | null; stale: boolean; onCheck: () => void;
  onOpen: (path: string, line?: number, column?: number) => void;
}) {
  const t = useMessages(devtoolMessages);
  const listed = Object.entries(editorProblems).flatMap(([path, items]) => items.map(item => ({ path, ...item })));
  const count = (run.problem !== null ? 1 : 0) + (run.failure ? 1 : 0) + listed.length;
  const failedChecks = checked && !stale ? checked.results.filter(item => !item.ok && !item.skipped).length : 0;
  return (
    <Box sx={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0, borderTop: 1, borderColor: 'divider' }}>
      <Tabs value={tab} onChange={(_, value: ConsoleTab) => onTab(value)}
        sx={{ minHeight: 34, flexShrink: 0, px: 1, '& .MuiTab-root': { minHeight: 34, textTransform: 'none', fontSize: 13, mr: 1 } }}>
        <Tab value="log" label={t('log')} />
        <Tab value="problems" label={<Badge color="error" badgeContent={count} sx={{ '& .MuiBadge-badge': { right: -12 } }}>{t('problems')}</Badge>} />
        <Tab value="check" label={<Badge color="error" badgeContent={failedChecks} sx={{ '& .MuiBadge-badge': { right: -12 } }}>{t('checkTab')}</Badge>} />
      </Tabs>
      <Box sx={{ flex: 1, minHeight: 0, overflow: 'auto', p: 1 }}>
        {tab === 'log' && <LogLines log={run.log} />}
        {tab === 'check' && <CheckResults checked={checked} stale={stale} onRun={onCheck} />}
        {tab === 'problems' && (
          <Stack gap={1}>
            {!count && <Typography variant="body2" color="text.secondary" sx={{ p: 1 }}>{t('noProblems')}</Typography>}
            {run.problem !== null && <ProblemAlert problem={run.problem} />}
            {run.failure && (
              <FailureAlert failure={run.failure}
                action={run.failure.file ? <Button color="inherit" size="small" onClick={() => onOpen(run.failure!.file!, run.failure!.line)}>{t('openFile')}</Button> : undefined} />
            )}
            {listed.map((item, index) => (
              <Alert key={index} severity="warning" variant="outlined" sx={{ py: 0, cursor: 'pointer' }} onClick={() => onOpen(item.path, item.line, item.column)}>
                <Typography variant="body2"><Box component="span" sx={{ fontFamily: 'monospace' }}>{t('where', { file: item.path, line: item.line })}</Box> · {item.message}</Typography>
              </Alert>
            ))}
          </Stack>
        )}
      </Box>
    </Box>
  );
}

// ---------------------------------------------------------------------------------------------------------------
// The editor

function Editor({ python, project, onNew, onOpen }: {
  python: PythonRuntime; project: Project; onNew: () => void; onOpen: (project: Project) => void;
}) {
  const t = useMessages(devtoolMessages);
  const theme = useTheme();
  const wide = useMediaQuery(theme.breakpoints.up('md'));
  const [files, setFiles] = useState<Files>(project.files);
  const [buffers, setBuffers] = useState<Files>(project.buffers ?? {});
  const paths = useMemo(() => orderedPaths(files), [files]);
  const [tabs, setTabs] = useState<string[]>(() => paths.filter(path => path === 'models.json' || path === 'driver.py'));
  const [active, setActive] = useState<string | null>(tabs[0] ?? paths[0] ?? null);
  const { name, kind } = useMemo(() => describe(project.id, files), [project.id, files]);
  const run = useDriverRun({ python, driverId: project.id, files, name, kindLabel: kind, keepState: true });
  const zip = useZipPicker(python, onOpen);
  const [editorProblems, setEditorProblems] = useState<Record<string, EditorProblem[]>>({});
  const [reveal, setReveal] = useState<Reveal | null>(null);
  const [modelsView, setModelsView] = useState<'form' | 'json'>('form');
  const [consoleTab, setConsoleTab] = useState<ConsoleTab>('log');
  const [checked, setChecked] = useState<Checked | null>(null);
  const [kept, setKept] = useState(true);
  // A new problem brings its tab forward; once it is fixed, the log comes back.
  useEffect(() => { setConsoleTab(current => (run.problem !== null || run.failure ? 'problems' : current === 'problems' ? 'log' : current)); },
    [run.problem, run.failure?.summary]);
  // The work is kept in the browser at every change (the unsaved changes too).
  useEffect(() => {
    const timer = window.setTimeout(() => setKept(keepProject({ id: project.id, name, files, buffers })), 400);
    return () => window.clearTimeout(timer);
  }, [project.id, name, files, buffers]);
  const runCheck = () => {
    setChecked({ files, results: python.check(project.id, files), at: new Date() });
    setConsoleTab('check');
  };
  const stale = !!checked && checked.files !== files;
  const [selection, setSelection] = useState<Selection>({ model: 0, channel: 0, item: null });
  const modelsText = buffers['models.json'] ?? files['models.json'];
  const parsed = useMemo(() => parseModels(modelsText), [modelsText]);
  const formShown = wide && active === 'models.json' && modelsView === 'form';

  const dirty = useMemo(() => new Set(Object.keys(buffers).filter(path => buffers[path] !== files[path])), [buffers, files]);
  const errors = useMemo(() => {
    const found = new Set<string>();
    if (run.failure?.file) found.add(run.failure.file);
    const described = problemFile(run.problem, files);
    if (described) found.add(described);
    for (const path of Object.keys(editorProblems)) found.add(path);
    return found;
  }, [run.failure, run.problem, files, editorProblems]);

  // Unsaved changes are not lost by closing the page unasked.
  useEffect(() => {
    if (!dirty.size) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty.size]);

  const [idRefused, setIdRefused] = useState(0);
  /**
   * An edit of a file. The manifest's id is the folder's name, the modules' import path and the class names: an
   * edit that changes it is undone (another id is a new integration).
   */
  const editText = (path: string, text: string) => {
    if (path === 'manifest.json' && idOf(text) !== undefined && idOf(text) !== project.id) {
      setIdRefused(value => value + 1);
      setBuffers(current => ({ ...current }));  // the editor shows the text before the edit again
      return;
    }
    setBuffers(current => ({ ...current, [path]: text }));
  };
  /** A capability from the palette onto the selected channel (the first one when none is). */
  const addFromPalette = (body: Capability) => {
    if (!('doc' in parsed)) return;
    const model = Math.min(selection.model, parsed.doc.models.length - 1);
    const { channels } = layoutOf(parsed.doc, model);
    if (!channels.length) return;
    const channel = Math.min(selection.channel, channels.length - 1);
    const added = withCapability(channels, channel, body);
    editText('models.json', stringify(withLayout(parsed.doc, model, added.channels), modelsText ?? ''));
    setSelection({ model, channel, item: added.item });
  };
  const paletteTarget = 'doc' in parsed ? (() => {
    const { channels } = layoutOf(parsed.doc, Math.min(selection.model, parsed.doc.models.length - 1));
    const channel = channels[Math.min(selection.channel, channels.length - 1)];
    return channel ? String(channel.channel) : null;
  })() : null;

  const openFile = (path: string, line?: number, column?: number) => {
    setTabs(current => current.includes(path) ? current : [...current, path]);
    setActive(path);
    // A jump to a line of models.json is a jump in its text.
    if (path === 'models.json' && line) setModelsView('json');
    if (line) setReveal(current => ({ path, line, column, nonce: (current?.nonce ?? 0) + 1 }));
  };
  const closeFile = (path: string) => {
    if (dirty.has(path) && !window.confirm(t('discardFile', { file: path }))) return;
    setBuffers(({ [path]: _, ...rest }) => rest);
    const left = tabs.filter(item => item !== path);
    setTabs(left);
    if (active === path) setActive(left[left.length - 1] ?? null);
  };
  const saveAll = () => {
    if (!dirty.size) return;
    setFiles(current => ({ ...current, ...buffers }));
    setBuffers({});
  };
  /** Ctrl+S / ⌘S: the open file only, like VSCode (the Save button saves them all). */
  const saveActive = () => {
    if (!active || !dirty.has(active)) return;
    const text = buffers[active];
    setFiles(current => ({ ...current, [active]: text }));
    setBuffers(({ [active]: _, ...rest }) => rest);
  };
  // Ctrl+S / ⌘S saves wherever the focus is (the editor has its own, the browser's "save page" never comes).
  const saveRef = useRef(saveActive);
  saveRef.current = saveActive;
  useEffect(() => {
    if (!wide) return;
    const keys = (event: globalThis.KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        event.preventDefault();
        saveRef.current();
      }
    };
    window.addEventListener('keydown', keys);
    return () => window.removeEventListener('keydown', keys);
  }, [wide]);
  const leave = (next: () => void) => { if (!dirty.size || window.confirm(t('discardAll'))) next(); };

  const status = dirty.size ? <Chip size="small" variant="outlined" label={t('unsaved', { count: dirty.size })} />
    : run.problem !== null || run.failure ? <Chip size="small" color="error" variant="outlined" label={t('statusError')} />
    : <Chip size="small" color="success" variant="outlined" label={t('statusRunning')} />;

  const topBar = (
    <Stack direction="row" alignItems="center" gap={1} sx={{ px: 2, py: 1, borderBottom: 1, borderColor: 'divider', flexWrap: 'wrap' }} useFlexGap>
      <Typography fontWeight={650} noWrap>{name}</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ fontFamily: 'monospace' }} noWrap>drivers/{project.id}/</Typography>
      {status}
      {checked && !stale && checked.results.every(item => item.ok) && <Chip size="small" color="success" icon={<CheckCircleOutline />} label={t('checkedChip')} />}
      {!kept && <Tooltip title={t('notKeptHint')}><Chip size="small" variant="outlined" color="warning" label={t('notKept')} /></Tooltip>}
      <Box sx={{ flex: 1 }} />
      {wide && <Button size="small" onClick={() => leave(onNew)}>{t('newDriver')}</Button>}
      {wide && <Button size="small" onClick={() => leave(zip.pick)}>{t('openZip')}</Button>}
      {wide && <Button size="small" variant={dirty.size ? 'contained' : 'outlined'} disabled={!dirty.size} onClick={saveAll}>{t('save')}</Button>}
      {wide && (
        <Tooltip title={dirty.size ? t('checkSavedOnly') : ''}>
          <Button size="small" variant="outlined" startIcon={<FactCheckOutlined />} onClick={runCheck}>{t('check')}</Button>
        </Tooltip>
      )}
      <Button size="small" variant="outlined" startIcon={<Download />} onClick={() => save(`${project.id}.zip`, python.zip(project.id, files))}>{t('download')}</Button>
      {zip.element}
    </Stack>
  );

  if (!wide) {
    // A phone only shows: the folder, the device and the console; the file opens read-only.
    return (
      <Box>
        {topBar}
        <Alert severity="info" sx={{ m: 2 }}>{t('phoneReadOnly')}</Alert>
        <PreviewPane run={run} python={python} editing={false} />
        <Box sx={{ height: 220, display: 'flex', flexDirection: 'column' }}><Console run={run} editorProblems={{}} tab={consoleTab === 'check' ? 'log' : consoleTab} onTab={setConsoleTab}
          checked={null} stale={false} onCheck={runCheck} onOpen={path => openFile(path)} /></Box>
        <FileTree paths={paths} active={active} dirty={dirty} errors={errors} onOpen={openFile} />
        {active && (
          <Box component="pre" sx={{ m: 2, p: 1.5, fontSize: 12, borderRadius: 1, bgcolor: 'action.hover', overflow: 'auto', maxHeight: 420 }}>{files[active]}</Box>
        )}
      </Box>
    );
  }

  return (
    <Box sx={{ height: 'calc(100vh - 65px)', display: 'flex', flexDirection: 'column' }}>
      {topBar}
      {zip.error && <Alert severity="error" onClose={zip.clear}>{zip.error}</Alert>}
      <Box sx={{ flex: 1, minHeight: 0, display: 'grid', gridTemplateColumns: '240px minmax(0, 1fr) 360px', gridTemplateRows: 'minmax(0, 1fr) 220px',
        gridTemplateAreas: '"tree editor preview" "tree console console"' }}>
        <Box sx={{ gridArea: 'tree', borderRight: 1, borderColor: 'divider', display: 'flex', flexDirection: 'column', minHeight: 0 }}>
          <FileTree paths={paths} active={active} dirty={dirty} errors={errors} onOpen={path => openFile(path)} />
          {formShown && 'doc' in parsed && <Palette onAdd={addFromPalette} target={paletteTarget} />}
        </Box>
        <Box sx={{ gridArea: 'editor', display: 'flex', flexDirection: 'column', minHeight: 0, minWidth: 0 }}>
          <FileEditor driverId={project.id} tabs={tabs} active={active} files={files} buffers={buffers} dirty={dirty} failure={run.failure} reveal={reveal}
            toolbar={active === 'manifest.json' ? (
              <Alert severity={idRefused ? 'warning' : 'info'} key={idRefused} sx={{ borderRadius: 0, py: 0, flexShrink: 0 }}>
                {t(idRefused ? 'idRefused' : 'idLocked', { id: project.id })}
              </Alert>
            ) : active === 'models.json' ? (
              <Stack direction="row" alignItems="center" gap={1.5} sx={{ px: 2, py: 0.75, borderBottom: 1, borderColor: 'divider', flexShrink: 0 }}>
                <ToggleButtonGroup size="small" exclusive value={modelsView} onChange={(_, value: 'form' | 'json' | null) => value && setModelsView(value)}>
                  <ToggleButton value="form" sx={{ px: 1.5, py: 0.25, textTransform: 'none' }}>{t('viewForm')}</ToggleButton>
                  <ToggleButton value="json" sx={{ px: 1.5, py: 0.25, textTransform: 'none' }}>JSON</ToggleButton>
                </ToggleButtonGroup>
                <Typography variant="caption" color="text.secondary">{t('viewSync')}</Typography>
              </Stack>
            ) : undefined}
            overlay={formShown ? ('doc' in parsed
              ? <ModelsForm doc={parsed.doc} text={modelsText ?? ''} selection={selection} onSelect={setSelection}
                  onText={text => editText('models.json', text)} onShowJson={() => setModelsView('json')} />
              : <Box sx={{ p: 2 }}><Alert severity="warning" action={<Button color="inherit" size="small" onClick={() => setModelsView('json')}>{t('showJson')}</Button>}>{t('formNeedsJson')}</Alert></Box>)
              : undefined}
            onSelect={setActive} onClose={closeFile} onEdit={editText} onSave={saveActive}
            onProblems={setEditorProblems} />
        </Box>
        <Box sx={{ gridArea: 'preview', borderLeft: 1, borderColor: 'divider', display: 'flex', flexDirection: 'column', minHeight: 0 }}>
          <PreviewPane run={run} python={python} editing />
        </Box>
        <Box sx={{ gridArea: 'console', display: 'flex', flexDirection: 'column', minHeight: 0 }}>
          <Console run={run} editorProblems={editorProblems} tab={consoleTab} onTab={setConsoleTab} checked={checked} stale={stale}
            onCheck={runCheck} onOpen={openFile} />
        </Box>
      </Box>
    </Box>
  );
}

export function Workbench({ startNew = false }: { startNew?: boolean }) {
  const t = useMessages(devtoolMessages);
  const python = usePython();
  const [project, setProject] = useState<Project | null>(null);
  const [creating, setCreating] = useState(startNew);
  // A new project is a new editor (its own tabs, buffers and driver session).
  const [opened, setOpened] = useState(0);
  const open = (next: Project) => {
    setProject(next);
    setOpened(value => value + 1);
    setCreating(false);
    // #/editor/new has done its job: a reload shows the kept work, not a new dialog over it.
    if (window.location.hash !== '#/editor') window.history.replaceState(null, '', '#/editor');
  };

  if (python.status === 'loading') {
    return <Container sx={{ py: 5 }}><Stack direction="row" gap={1.5} alignItems="center"><CircularProgress size={20} /><Typography>{t('pythonLoading')}</Typography></Stack></Container>;
  }
  if (python.status === 'failed') return <Container sx={{ py: 5 }}><Alert severity="error">{t('pythonFailed', { error: python.error })}</Alert></Container>;
  return (
    <>
      {project
        ? <Editor key={opened} python={python.runtime} project={project} onNew={() => setCreating(true)} onOpen={open} />
        : <StartScreen python={python.runtime} onNew={() => setCreating(true)} onOpen={open} />}
      <NewDriverDialog python={python.runtime} open={creating} onClose={() => setCreating(false)} onCreate={open} />
    </>
  );
}
