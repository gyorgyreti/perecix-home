import { AiSignInPage } from './AiSignInPage';
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react';
import ScienceOutlined from '@mui/icons-material/ScienceOutlined';
import VisibilityOffOutlined from '@mui/icons-material/VisibilityOffOutlined';
import VisibilityOutlined from '@mui/icons-material/VisibilityOutlined';
import HomeOutlined from '@mui/icons-material/HomeOutlined';
import { Alert, AppBar, Badge, BottomNavigation, BottomNavigationAction, Box, Button, ButtonBase, Card, Chip, CircularProgress, Container, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, IconButton, Paper, Snackbar, Stack, TextField, ToggleButton, ToggleButtonGroup, Toolbar, Tooltip, Typography, useMediaQuery } from '@mui/material';
import GridViewOutlined from '@mui/icons-material/GridViewOutlined';
import HubOutlined from '@mui/icons-material/HubOutlined';
import Add from '@mui/icons-material/Add';
import AdminPanelSettingsOutlined from '@mui/icons-material/AdminPanelSettingsOutlined';
import DashboardCustomizeOutlined from '@mui/icons-material/DashboardCustomizeOutlined';
import KeyOutlined from '@mui/icons-material/KeyOutlined';
import {
  AppLogo, ApiError, applyOrder, browserLanguage, translateDevices, ControllerFullView, describeDevice, realDeviceId, splitChannels, ControllerSurface, DeviceFullView, DeviceWidget, effectiveSize, I18nProvider,
  availableSizes, ClockTile, SCREEN_TARGET, isLanguage, layoutKey, platformMessages, resolveDefinition, translator, WidgetCell, type ScreenTile,
  type AccountPreferences, type AnalyticsRange, type Controller, type DashboardState, type Device, type DeviceCommand,
  type DeviceSettingsApi, type DeviceViewProps, type FullViewTab, type Language, type WidgetSize,
  type CameraAccess,
} from '@george-home/shared-ui';
import { accountMessages } from '../accountMessages';
import type { CentralApi, ConnectionStatus, RegistrationData, SetupState } from '../data/api';
import { CentralRoleCard, ConnectionBanner, ControllerAlerts } from './CentralRole';
import { UpdateBanner } from './UpdateBanner';
import { PluginBanner } from './PluginBanner';
import { SatelliteIndicator } from './SatelliteIndicator';
import { VoiceIndicator } from './VoiceIndicator';
import { ControllerRunLog } from './ControllerRunLog';
import { registry } from '../registry';
import { AddDeviceDialog } from './AddDeviceDialog';
import { LabelsDialog } from './LabelsDialog';
import { TagBar } from './TagBar';
import { AddControllerDialog, InstallCard } from './AddControllerDialog';
import { AssistantWidget } from './AssistantWidget';
import { AiApprovals } from './AiApprovals';
import type { AiApproval, AiStopped } from '../data/api';
import { HandoverDialog } from './HandoverDialog';
import { appMessages } from '../messages';
import { AccessRequestDialog, type AccessRequestPreset } from './AccessRequestDialog';
import { AccountMenu, GuestMenu } from './AccountMenu';
import { API_ROUTE, ApiDocsPage, apiDeviceId, readApiRoute, type ApiDeviceOption } from './ApiDocsPage';
import { backToList, openFromList, readScreensRoute, ScreenEditorPage, ScreenKioskPage, ScreensPage, SCREENS_ROUTE, type ScreensRoute } from './ScreensPage';
import type { ScreenDeviceOption } from './screenParts';
import { screensMessages } from '../screensMessages';
import { ADMIN_PLUGINS_ROUTE, ADMIN_ROUTE, AdminPage, readAdminRoute, type AdminRoute } from './AdminPage';
import { AutomationPage, AUTOMATIONS_ROUTE, readAutomationRoute, SCENES_ROUTE, type AutomationView } from './AutomationPage';
import { BlockedAutomations } from './LoopGuard';
import { automationMessages } from '../automationMessages';
import AutoModeOutlined from '@mui/icons-material/AutoModeOutlined';
import { SetupWizard } from './SetupWizard';
import { AuthPage, readResetToken, ResetPasswordPage, type AuthMode } from './AuthPage';
import { NotificationBell } from './NotificationBell';
import { LayoutEditor, SortableWidget } from './LayoutEditor';
import { SettingsPage } from './SettingsPage';

interface GeorgeHomeProps {
  dataSource: CentralApi;
}

/** Installed device packages by device kind; unknown kinds get a generic fallback. */

// The network map (with its graph library) loads only when someone opens it.
const NetworkMap = lazy(() => import('./NetworkMap'));

const DEVICE_ROUTE = '#/eszkoz/';
const CONTROLLER_ROUTE = '#/vezerlo/';
const SETTINGS_ROUTE = '#/beallitasok';
const REGISTER_ROUTE = '#/regisztracio';
/** An AI app's sign-in (the central's /oauth/authorize sends the browser here). */
const AI_SIGN_IN_ROUTE = '#/ai-engedely/';
const LANGUAGE_KEY = 'george-home-language';

type Route = { page: 'device'; target: string; deviceId: string; tab: FullViewTab } | { page: 'controller'; target: string } | { page: 'settings' }
  | { page: 'admin'; admin: AdminRoute } | { page: 'automation'; view: AutomationView } | { page: 'screens'; screens: ScreensRoute } | { page: 'api'; device?: string } | { page: 'aiSignIn'; id: string } | undefined;

/** Address part of the full view's tabs; the control tab has none. */
const TAB_PATHS: Record<FullViewTab, string> = { control: '', analytics: 'analitika', settings: 'beallitasok' };

function deviceHash(target: string, deviceId: string, tab: FullViewTab = 'control') {
  return `${DEVICE_ROUTE}${encodeURIComponent(target)}/${encodeURIComponent(deviceId)}${TAB_PATHS[tab] ? `/${TAB_PATHS[tab]}` : ''}`;
}

/** "#/eszkoz/<target>/<device id>[/analitika|/beallitasok]" or "#/beallitasok"; anything else is the overview. */
function readRoute(): Route {
  if (location.hash === SETTINGS_ROUTE) return { page: 'settings' };
  if (location.hash.startsWith(AI_SIGN_IN_ROUTE)) return { page: 'aiSignIn', id: decodeURIComponent(location.hash.slice(AI_SIGN_IN_ROUTE.length)) };
  const screens = readScreensRoute(location.hash);
  if (screens) return { page: 'screens', screens };
  const api = readApiRoute(location.hash);
  if (api) return { page: 'api', ...api };
  const admin = readAdminRoute(location.hash);
  if (admin) return { page: 'admin', admin };
  const automation = readAutomationRoute(location.hash);
  if (automation) return { page: 'automation', view: automation };
  if (location.hash.startsWith(CONTROLLER_ROUTE)) {
    const target = decodeURIComponent(location.hash.slice(CONTROLLER_ROUTE.length).split('/')[0]);
    return target ? { page: 'controller', target } : undefined;
  }
  if (!location.hash.startsWith(DEVICE_ROUTE)) return undefined;
  const [target, deviceId, tabPath] = location.hash.slice(DEVICE_ROUTE.length).split('/').map(decodeURIComponent);
  const tab = (Object.keys(TAB_PATHS) as FullViewTab[]).find(key => TAB_PATHS[key] === (tabPath ?? '')) ?? 'control';
  return target && deviceId ? { page: 'device', target, deviceId, tab } : undefined;
}

/** Language before the account's choice is known: last choice in this browser, else the browser's. */
function initialLanguage(): Language {
  try {
    const stored = localStorage.getItem(LANGUAGE_KEY);
    if (isLanguage(stored)) return stored;
  } catch { /* storage unavailable */ }
  return browserLanguage();
}

function rememberLanguage(language: Language) {
  try { localStorage.setItem(LANGUAGE_KEY, language); } catch { /* storage unavailable */ }
}

/** Which value of a device a command changes; commands for the same value replace each other. */
function commandField(command: DeviceCommand) {
  return command.on !== undefined ? 'on' : command.brightness !== undefined ? 'brightness' : `action:${command.action}`;
}

/** "channel/capability/instance" of a capability command that sets values; undefined for anything else. */
function capabilitySetAddress(command: DeviceCommand) {
  const params = (command as { params?: Record<string, unknown> }).params;
  if (command.action !== 'capability' || !params || typeof params.set !== 'object') return undefined;
  return `${params.channel}/${params.capability}/${params.instance ?? 1}`;
}

function sameCommand(a: DeviceCommand, b: DeviceCommand) {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** The part of a command that can be shown optimistically. */
function requestedState(command: DeviceCommand): { on?: boolean; brightness?: number } {
  if (command.on !== undefined) return { on: command.on };
  if (command.brightness !== undefined) return { brightness: command.brightness };
  return {};
}

interface PendingCommand {
  command: DeviceCommand;
  queued: DeviceCommand[];
  failed: boolean;
}

interface PendingDevice {
  requested: { on?: boolean; brightness?: number };
  interactive: boolean;
}

type Group = Controller & { target: string };
type DeleteRequest = { kind: 'controller'; id: string; name: string } | { kind: 'device'; target: string; id: string; name: string };
type OrderOverride = { location_order?: string[]; device_order: Record<string, string[]> };

/** The dev stack's own machine (DEV, `edge-dev`): its built-in Hungarian name in the UI's language. A name the
 * admin gave it is kept as given. */
const DEV_MACHINE = { id: 'edge-dev', hu: 'Fejlesztői gép', en: 'Dev machine' };
function devMachineName<T>(state: T, language: string): T {
  const edges = (state as { edges?: { id: string; name?: string }[] } | undefined)?.edges;
  if (language === 'hu' || !Array.isArray(edges)) return state;
  return { ...state, edges: edges.map(edge => edge.id === DEV_MACHINE.id && edge.name === DEV_MACHINE.hu
    ? { ...edge, name: DEV_MACHINE.en } : edge) } as T;
}

export function GeorgeHome({ dataSource }: GeorgeHomeProps) {
  const [rawState, setState] = useState<DashboardState>();
  const [loggedIn, setLoggedIn] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [edit, setEditState] = useState<{ target: string; id: string; label: string; value: string; kind?: 'location' }>();
  const [editError, setEditError] = useState('');
  const setEdit: typeof setEditState = value => {
    setEditError('');
    setEditState(value);
  };
  const [toDelete, setToDelete] = useState<DeleteRequest>();
  const [authMode, setAuthMode] = useState<AuthMode>(() => (location.hash === REGISTER_ROUTE ? 'register' : 'login'));
  // A new home's first start: undefined until the central has answered, null when it cannot say (then: sign-in).
  const [setup, setSetup] = useState<SetupState | null | undefined>(dataSource.getSetup ? undefined : null);
  const [settingUp, setSettingUp] = useState(false);
  const [resetToken, setResetToken] = useState(() => readResetToken(location.hash));
  const [notice, setNotice] = useState('');
  // A paired machine's controller to (re)install: the dialog with a new code.
  const [pairFor, setPairFor] = useState<{ id: string; name: string }>();
  // Admins: adding real devices to a controller, and handing a device to another controller.
  const [addingTo, setAddingTo] = useState<{ target: string; name: string }>();
  // The tag the overview is filtered by (null: every device), and the device whose tags are being edited.
  const [tagFilter, setTagFilter] = useState<string | null>(null);
  // "Hide simulated devices" (this browser's choice, remembered here): the cards and the map show the real ones.
  const [hideSimulated, setHideSimulatedState] = useState(() => {
    try { return window.localStorage.getItem('gh.hideSimulated') === '1'; } catch { return false; }
  });
  const setHideSimulated = (hide: boolean) => {
    setHideSimulatedState(hide);
    try { window.localStorage.setItem('gh.hideSimulated', hide ? '1' : '0'); } catch { /* private window: this visit only */ }
  };
  const [labelling, setLabelling] = useState<{ target: string; device: Device }>();
  const [handingOver, setHandingOver] = useState<{ target: string; deviceId: string; deviceName: string; sourceName: string; preferred?: string }>();
  const [requestDialog, setRequestDialog] = useState<{ preset?: AccessRequestPreset }>();
  const [addOpen, setAddOpen] = useState(false);
  const [editingLayout, setEditingLayout] = useState(false);
  const narrow = useMediaQuery('(max-width:599.95px)');
  // Small phones: the app bar's buttons only fit without the DEV chip.
  const tiny = useMediaQuery('(max-width:419.95px)');
  const [pendingDevices, setPendingDevices] = useState<Record<string, PendingDevice>>({});
  const pendingRef = useRef(new Map<string, PendingCommand>());
  const [route, setRoute] = useState(readRoute);
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [language, setLanguage] = useState(initialLanguage);
  // Choices made in this session until the central's state confirms them.
  const [layoutOverrides, setLayoutOverrides] = useState<Record<string, WidgetSize | null>>({});
  const [orderOverride, setOrderOverride] = useState<OrderOverride>({ device_order: {} });
  const [viewOverride, setViewOverride] = useState<'cards' | 'map'>();

  // The drivers' own words (channel names, labels) in the UI's language, for every view at once.
  const state = useMemo(() => devMachineName(translateDevices(rawState, language), language), [rawState, language]);
  const t = useMemo(() => translator(appMessages, language), [language]);
  const pt = useMemo(() => translator(platformMessages, language), [language]);
  const at = useMemo(() => translator(accountMessages, language), [language]);
  const ut = useMemo(() => translator(automationMessages, language), [language]);
  const st = useMemo(() => translator(screensMessages, language), [language]);
  const preferences: AccountPreferences = state?.preferences ?? {};
  const account = state?.account;
  // What the user's AI waits for (approval cards) and the emergency stop (the central's state, live).
  const aiState = (state as { ai?: { approvals?: AiApproval[]; stopped?: AiStopped } } | undefined)?.ai;
  const isAdmin = account?.role === 'admin';
  // News in the live state (requests, notifications) make the account pages fetch their lists again.
  const refreshKey = `${state?.requests_pending ?? 0}/${state?.notifications?.unread ?? 0}/${state?.notifications?.items[0]?.id ?? ''}`;

  useEffect(() => {
    const onHashChange = () => setRoute(readRoute());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  // The account's language wins once known; only a change on the central applies it again.
  useEffect(() => {
    if (isLanguage(preferences.language)) {
      setLanguage(preferences.language);
      rememberLanguage(preferences.language);
    }
  }, [preferences.language]);

  useEffect(() => { document.documentElement.lang = language; }, [language]);

  useEffect(() => {
    const layout = state?.layout ?? {};
    setLayoutOverrides(current => {
      const remaining = Object.entries(current).filter(([key, size]) => (layout[key] ?? null) !== size);
      return remaining.length === Object.keys(current).length ? current : Object.fromEntries(remaining);
    });
  }, [state?.layout]);

  useEffect(() => {
    // Drop overrides the central has confirmed.
    setOrderOverride(current => {
      const locations = current.location_order && current.location_order.join() !== (preferences.location_order ?? []).join()
        ? current.location_order : undefined;
      const devices = Object.fromEntries(Object.entries(current.device_order)
        .filter(([target, ids]) => ids.join() !== (preferences.device_order?.[target] ?? []).join()));
      return locations === current.location_order && Object.keys(devices).length === Object.keys(current.device_order).length
        ? current : { location_order: locations, device_order: devices };
    });
  }, [preferences.location_order, preferences.device_order]);

  useEffect(() => {
    let active = true;
    void dataSource.load().then(value => {
      if (active) {
        setState(value);
        setLoggedIn(true);
      }
    }).catch(() => {
      if (active) setLoggedIn(false);
    });
    return () => { active = false; };
  }, [dataSource]);

  useEffect(() => {
    if (!loggedIn) return;
    return dataSource.subscribe(setState, reason => {
      // The session ended in another tab or expired: the login page, not an error.
      if (reason instanceof ApiError && reason.status === 401) {
        setLoggedIn(false);
        setState(undefined);
        return;
      }
      setError(reason.message);
    });
  }, [dataSource, loggedIn]);

  // Lost while the central role moves to another controller; the data source finds the new central.
  const [connection, setConnection] = useState<ConnectionStatus>('live');
  useEffect(() => dataSource.watchConnection?.(setConnection), [dataSource]);

  /** Explains an error in the user's language where the central's status allows it. */
  const describe = useCallback((reason: unknown) => {
    if (reason instanceof ApiError && reason.code === 'forbidden') return at('errorForbidden');
    if (reason instanceof ApiError && reason.status === 403) return t('errorFixed');
    if (reason instanceof ApiError && reason.status === 501) return t('errorNotSupported');
    if (reason instanceof ApiError && reason.code === 'not_learned') return t('errorNotLearned');
    if (reason instanceof ApiError && reason.code === 'announce_no_voice') return t('errorAnnounceNoVoice');
    if (reason instanceof ApiError && reason.code === 'controller_outdated') return t('errorControllerOutdated');
    return reason instanceof Error ? reason.message : t('errorGeneric');
  }, [t, at]);

  const changeLanguage = useCallback((next: Language) => {
    setLanguage(next);
    rememberLanguage(next);
    if (loggedIn) void dataSource.setPreferences({ language: next }).catch(reason => setError(describe(reason)));
  }, [dataSource, loggedIn, describe]);

  // Saved order first; locations without a saved position follow, online ones first.
  const groups: Group[] = useMemo(() => {
    if (!state) return [];
    const all: Group[] = [
      // A device with its channels on tiles of their own becomes one tile per channel.
      ...state.edges.map(edge => ({ ...edge, devices: splitChannels(edge.devices), target: edge.id })),
    ].sort((a, b) => Number(b.online) - Number(a.online));
    return applyOrder(all, orderOverride.location_order ?? preferences.location_order, group => group.target);
  }, [state, t, orderOverride.location_order, preferences.location_order]);

  // Every tag of the devices the user sees, each once whatever its case, in alphabetical order.
  const knownTags = useMemo(() => {
    const found = new Map<string, string>();
    for (const group of groups) for (const device of group.devices) for (const tag of device.tags ?? []) {
      if (!found.has(tag.toLocaleLowerCase())) found.set(tag.toLocaleLowerCase(), tag);
    }
    return [...found.values()].sort((a, b) => a.localeCompare(b, language));
  }, [groups, language]);
  const hasTag = (tags: string[] | undefined, tag: string) => (tags ?? []).some(item => item.toLocaleLowerCase() === tag.toLocaleLowerCase());
  // A filter whose tag is gone (removed meanwhile) shows everything again.
  const activeTag = tagFilter && knownTags.some(tag => tag.toLocaleLowerCase() === tagFilter.toLocaleLowerCase()) ? tagFilter : null;

  const devicesOf = (group: Group) => applyOrder(group.devices,
    orderOverride.device_order[group.target] ?? preferences.device_order?.[group.target], device => device.id);

  const summary = useMemo(() => {
    let on = 0;
    let offline = 0;
    for (const group of groups) {
      for (const device of group.devices) {
        const online = group.online && device.online !== false;
        if (!online) offline += 1;
        else if (device.kind !== 'weather_station' && device.on) on += 1;
      }
    }
    // English plural endings; Hungarian ignores them.
    const plural = (n: number) => (n === 1 ? '' : 's');
    return t('summary', { locations: groups.length, ls: plural(groups.length), on, os: plural(on),
      offline: offline ? t('offlineCount', { count: offline, s: plural(offline) }) : t('allReachable') });
  }, [groups, t]);

  async function perform(action: () => Promise<void>) {
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (reason) {
      setError(describe(reason));
    } finally {
      setBusy(false);
    }
  }

  async function signedIn() {
    setError('');
    setState(await dataSource.load());
    setLoggedIn(true);
    if (location.hash === REGISTER_ROUTE) history.replaceState(null, '', location.pathname + location.search);
    setRoute(readRoute());
  }

  useEffect(() => {
    let active = true;
    dataSource.getSetup?.().then(value => {
      if (!active) return;
      setSetup(value);
      setSettingUp(value.needed);
    }).catch(() => { if (active) setSetup(null); });
    return () => { active = false; };
  }, [dataSource]);

  // After a power cut without internet the home's clock is behind: the admin's browser knows better.
  const tellsTime = !!setup?.installed && state?.account?.role === 'admin';
  useEffect(() => {
    if (tellsTime) dataSource.tellTime?.(Date.now() / 1000).catch(() => { /* the home keeps its own time */ });
  }, [tellsTime, dataSource]);

  async function setUp(data: RegistrationData) {
    await dataSource.setUp!({ ...data, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, now: Date.now() / 1000 });
    await signedIn();
  }

  async function signIn(email: string, password: string, code?: string) {
    await dataSource.login(email, password, code);
    await signedIn();
  }

  async function register(data: RegistrationData) {
    await dataSource.register(data);
    await signedIn();
  }

  function changeAuthMode(mode: AuthMode) {
    setAuthMode(mode);
    history.replaceState(null, '', mode === 'register' ? REGISTER_ROUTE : location.pathname + location.search);
  }

  const openRequest = (preset?: AccessRequestPreset) => setRequestDialog({ preset });

  function logout() {
    void perform(async () => {
      await dataSource.logout();
      setLoggedIn(false);
      setState(undefined);
      setEditingLayout(false);
      setAuthMode('login');
      if (location.hash) history.replaceState(null, '', location.pathname + location.search);
      setRoute(undefined);
    });
  }

  // Rename and delete are offered for every item; the central decides (fixed mocks are refused).
  const editController = (group: Group) =>
    setEdit({ target: group.target, id: group.id, label: t('controllerName'), value: group.name });
  const editDevice = (target: string, device: Device) =>
    setEdit({ target, id: device.id, label: t('deviceName'), value: device.name });

  function commandDevice(target: string, device: Device, command: DeviceCommand) {
    const key = JSON.stringify([target, device.id]);
    const pending = pendingRef.current.get(key);
    if (pending) {
      if (pending.failed) return;
      if (command.action !== undefined) {
        // Remote keys are never merged: three presses of "volume up" are three commands. A colour or an animation
        // is a setting, not a press: while dragging only the newest waits.
        if (command.action === 'color' || command.action === 'effect') {
          pending.queued = pending.queued.filter(item => item.action !== command.action);
        }
        // A capability's setting (e.g. one relay of a Shelly): only the newest waits for the same channel and
        // capability; another relay's command keeps its place.
        const address = capabilitySetAddress(command);
        if (address) pending.queued = pending.queued.filter(item => capabilitySetAddress(item) !== address);
        pending.queued.push(command);
        return;
      }
      // Only the latest request per value is kept; one equal to the running command is dropped.
      const field = commandField(command);
      pending.queued = pending.queued.filter(item => commandField(item) !== field);
      if (commandField(pending.command) !== field || !sameCommand(pending.command, command)) pending.queued.push(command);
      setPendingDevices(current => ({
        ...current,
        [key]: { requested: { ...current[key]?.requested, ...requestedState(command) }, interactive: true },
      }));
      return;
    }
    const operation: PendingCommand = { command, queued: [], failed: false };
    pendingRef.current.set(key, operation);
    setPendingDevices(current => ({ ...current, [key]: { requested: requestedState(command), interactive: true } }));
    setError('');
    void (async () => {
      try {
        while (true) {
          setState(await dataSource.command(target, realDeviceId(device), operation.command));
          const nextCommand = operation.queued.shift();
          if (!nextCommand) break;
          operation.command = nextCommand;
        }
      } catch (reason) {
        operation.failed = true;
        operation.queued = [];
        setPendingDevices(current => ({
          ...current,
          [key]: { requested: current[key].requested, interactive: false },
        }));
        const message = describe(reason);
        try {
          setState(await dataSource.load());
          setError(message);
        } catch {
          setError(message);
        }
      } finally {
        pendingRef.current.delete(key);
        setPendingDevices(current => {
          const next = { ...current };
          delete next[key];
          return next;
        });
      }
    })();
  }

  /** Platform view of a device: optimistic state, pending command and the command sender. */
  function viewFor(target: string, controller: Controller, device: Device): DeviceViewProps {
    const online = controller.online && device.online !== false;
    const key = JSON.stringify([target, device.id]);
    // A command accepted from another session also locks the device until it finishes.
    const accepted = state?.commands.find(command => command.edge_id === target &&
      command.device_id === realDeviceId(device) && ['queued', 'delivered'].includes(command.status) &&
      command.expires_at * 1000 > Date.now());
    const acceptedState = accepted?.brightness !== undefined ? { brightness: accepted.brightness }
      : accepted?.on !== undefined ? { on: accepted.on } : undefined;
    const requested = pendingDevices[key]?.requested ?? acceptedState;
    const visibleDevice = requested && online && device.kind !== 'weather_station' ? { ...device, ...requested } : device;
    // A camera's access by its key (the device's id, or "<device id>~<channel>" for another lens of it).
    const cameraOf = (key: string): CameraAccess => ({
      key: `${target}/${key}`,
      snapshot: width => dataSource.cameraSnapshotSized ? dataSource.cameraSnapshotSized(target, key, width)
        : dataSource.cameraSnapshot!(target, key),
      events: () => dataSource.cameraEvents!(target, key),
      eventPicture: id => dataSource.cameraEventPicture!(target, key, id),
      live: dataSource.cameraLive ? signal => dataSource.cameraLive!(target, key, signal) : undefined,
      replay: dataSource.cameraReplay ? (start, signal) => dataSource.cameraReplay!(target, key, start, signal) : undefined,
      storage: dataSource.cameraStorage ? () => dataSource.cameraStorage!(target, key) : undefined,
      recordings: dataSource.cameraRecordings ? () => dataSource.cameraRecordings!(target, key) : undefined,
      recording: dataSource.cameraRecording ? (id, copy) => dataSource.cameraRecording!(target, key, id, copy) : undefined,
      recordingUrl: dataSource.cameraRecordingUrl ? id => dataSource.cameraRecordingUrl!(target, key, id) : undefined,
      recordingThumb: dataSource.cameraRecordingThumb ? id => dataSource.cameraRecordingThumb!(target, key, id) : undefined,
      deleteRecording: dataSource.cameraDeleteRecording && device.access !== 'view'
        ? (id, copy) => dataSource.cameraDeleteRecording!(target, key, id, copy) : undefined,
      keepRecording: dataSource.cameraKeepRecording && device.access !== 'view'
        ? (id, keep, copy) => dataSource.cameraKeepRecording!(target, key, id, keep, copy) : undefined,
      mirror: dataSource.cameraMirror ? () => dataSource.cameraMirror!(target, key) : undefined,
      setMirror: dataSource.cameraSetMirror && device.access !== 'view'
        ? setting => dataSource.cameraSetMirror!(target, key, setting) : undefined,
      talk: dataSource.cameraTalk && device.access !== 'view'
        ? (session, data, end) => dataSource.cameraTalk!(target, key, session, data, end) : undefined,
      // The media players the user may control that can play an address (Cast devices).
      players: () => (state?.edges ?? []).flatMap(edge => edge.devices
        .filter(other => other.driver === 'cast' && other.access !== 'view' && Array.isArray((other as { channels?: unknown }).channels))
        .map(other => ({ target: edge.id, device_id: realDeviceId(other), channel: 1, name: other.name }))),
      cast: dataSource.cameraCast ? player => dataSource.cameraCast!(target, key, player) : undefined,
    });
    return {
      device: visibleDevice,
      online,
      // A protected device is not switched by anyone (the controller refuses too).
      readOnly: device.access === 'view' || !!device.protected,
      pending: requested !== undefined,
      interactivePending: pendingDevices[key]?.interactive,
      pendingLabel: requested?.brightness !== undefined && visibleDevice.kind !== 'weather_station'
        ? `${pt('pendingState', { state: visibleDevice.on ? pt('stateOn') : pt('stateOff') })} · ${requested.brightness}%`
        : undefined,
      send: command => commandDevice(target, device, command),
      sendLive: dataSource.liveDevice ? value => dataSource.liveDevice!(target, realDeviceId(device), value) : undefined,
      setCustomApps: isAdmin && dataSource.setDeviceApps ? apps => dataSource.setDeviceApps!(target, realDeviceId(device), apps) : undefined,
      installer: isAdmin,
      // A problem its settings put right (its account, its password): the warning above the view opens them.
      openSettings: isAdmin ? () => {
        history.replaceState(history.state, '', deviceHash(target, device.id, 'settings'));
        setRoute(readRoute());
      } : undefined,
      simulate: isAdmin && device.simulated && dataSource.simulateEvent
        ? action => dataSource.simulateEvent!(target, { device_id: realDeviceId(device), action }) : undefined,
      camera: dataSource.cameraSnapshot && dataSource.cameraEvents && dataSource.cameraEventPicture && ((device.kind as string) === 'camera'
        // A device of another kind with a camera on it (a Tapo camera: its driver's devices are all one kind).
        || ((device as { channels?: { capabilities?: { type?: string }[] }[] }).channels ?? [])
          .some(channel => (channel.capabilities ?? []).some(item => item.type === 'camera'))) ? {
        ...cameraOf(realDeviceId(device)),
        // Each lens of a camera with more (a dual-lens camera): "<device id>~<channel>" from the second on.
        lens: (channel: number) => cameraOf(channel === 1 ? realDeviceId(device) : `${realDeviceId(device)}~${channel}`),
        // Where its lenses' pictures are: the user's own over the admin's (for everyone).
        lenses: {
          home: device.camera_layout ?? null, mine: state?.camera_layouts?.[`${target}/${realDeviceId(device)}`] ?? null, admin: isAdmin,
          save: dataSource.setCameraLayout ? (layout, scope) => dataSource.setCameraLayout!(target, realDeviceId(device), layout, scope)
            .then(async () => setState(await dataSource.load())) : undefined,
        },
      } : undefined,
    };
  }

  function chosenSize(target: string, deviceId: string): WidgetSize | null {
    const key = layoutKey(target, deviceId);
    return key in layoutOverrides ? layoutOverrides[key] : state?.layout?.[key] ?? null;
  }

  function changeSize(target: string, device: Device, size: WidgetSize) {
    // Choosing the default size clears the stored choice.
    const stored = size === resolveDefinition(registry, device).defaultSize ? null : size;
    const key = layoutKey(target, device.id);
    setLayoutOverrides(current => ({ ...current, [key]: stored }));
    void dataSource.setWidgetSize(target, device.id, stored).catch(() => {
      setLayoutOverrides(current => {
        const next = { ...current };
        delete next[key];
        return next;
      });
      setError(t('errorSizeSave'));
    });
  }

  function saveLocationOrder(order: string[]) {
    setOrderOverride(current => ({ ...current, location_order: order }));
    void dataSource.setPreferences({ location_order: order }).catch(() => {
      setOrderOverride(current => ({ ...current, location_order: undefined }));
      setError(t('errorOrderSave'));
    });
  }

  function saveDeviceOrder(target: string, order: string[]) {
    setOrderOverride(current => ({ ...current, device_order: { ...current.device_order, [target]: order } }));
    void dataSource.setPreferences({ device_order: { [target]: order } }).catch(() => {
      setOrderOverride(current => {
        const devices = { ...current.device_order };
        delete devices[target];
        return { ...current, device_order: devices };
      });
      setError(t('errorOrderSave'));
    });
  }

  // Cards or network map; the choice is stored per user (cards is the default, stored as nothing).
  const overviewView = viewOverride ?? preferences.overview_view ?? 'cards';
  function changeView(next: 'cards' | 'map') {
    setViewOverride(next);
    void dataSource.setPreferences({ overview_view: next === 'cards' ? null : next }).catch(() => {
      setViewOverride(undefined);
      setError(t('errorViewSave'));
    });
  }

  const navigate = (hash: string) => {
    setEditingLayout(false);
    location.hash = hash;
    // Marks the new history entry, so "Vissza" can return with the browser's back step.
    history.replaceState({ fromDashboard: true }, '');
  };
  const goHome = () => {
    history.replaceState(null, '', location.pathname + location.search);
    setRoute(undefined);
  };
  const goBack = useCallback(() => {
    if (history.state?.fromDashboard) history.back();
    else history.replaceState(null, '', location.pathname + location.search);
    setRoute(readRoute());
  }, []);

  const fullViewTarget = route?.page === 'device' ? route.target : undefined;
  // A channel tile's full view: settings, history and diagnostics are its device's.
  const fullViewDevice = route?.page === 'device' ? route.deviceId.split('#')[0] : undefined;
  // Stable per device: the settings tab reloads when this changes.
  const settingsApi = useMemo<DeviceSettingsApi | undefined>(() => fullViewTarget && fullViewDevice ? {
    load: () => dataSource.getDeviceSettings(fullViewTarget, fullViewDevice),
    save: values => dataSource.saveDeviceSettings(fullViewTarget, fullViewDevice, values),
    runAction: (action, params) => dataSource.runDeviceAction(fullViewTarget, fullViewDevice, action, params),
  } : undefined, [dataSource, fullViewTarget, fullViewDevice]);
  // Also stable: a new function would make the analytics tab fetch again on every live update.
  const loadAnalytics = useCallback((range: AnalyticsRange) => dataSource.getAnalytics(fullViewTarget!, fullViewDevice!, range),
    [dataSource, fullViewTarget, fullViewDevice]);

  const changeTab = (tab: FullViewTab) => {
    if (route?.page !== 'device') return;
    // Tabs replace the address (no history entry), so "Vissza" still returns to the overview.
    history.replaceState(history.state, '', deviceHash(route.target, route.deviceId, tab));
    setRoute(readRoute());
  };

  const fullView = route?.page === 'device' ? groups
    .filter(group => group.target === route.target)
    .flatMap(group => group.devices.filter(device => device.id === route.deviceId).map(device => ({ group, device })))[0]
    : undefined;

  /** The whole device behind a tile (a channel tile's own device, as the central reports it). */
  const deviceOf = (target: string, device: Device): Device => (device.parent_id
    ? state?.edges.find(edge => edge.id === target)?.devices.find(item => item.id === device.parent_id) ?? device : device);

  /** The devices shown: by the tag filter (the layout editor always gets them all). */
  const anySimulated = groups.some(group => devicesOf(group).some(device => (device as { simulated?: boolean }).simulated));
  const unhidden = (group: Group) => (hideSimulated ? devicesOf(group).filter(device => !(device as { simulated?: boolean }).simulated) : devicesOf(group));
  const shownDevices = (group: Group) => (activeTag ? unhidden(group).filter(device => hasTag(device.tags, activeTag)) : unhidden(group));

  /** Every device (and channel) with the tag, on or off at once: those the user may control and that are online. */
  function switchTag(tag: string, on: boolean) {
    for (const group of groups) {
      for (const device of group.devices) {
        const view = viewFor(group.target, group, device);
        if (!hasTag(device.tags, tag) || !view.online || view.readOnly || (device.access && device.access !== 'control')) continue;
        if (Array.isArray((device as { channels?: unknown }).channels)) {
          for (const channel of describeDevice(device).channels) {
            if (!hasTag(channel.tags, tag)) continue;
            const item = channel.capabilities.find(capability => ['switch', 'light', 'media'].includes(capability.type));
            if (item) commandDevice(group.target, device, { action: 'capability', params: { channel: channel.index,
              capability: item.type, instance: item.instance ?? 1, set: { on } } } as unknown as DeviceCommand);
          }
        } else if ('on' in device && typeof device.on === 'boolean') {
          commandDevice(group.target, device, { on });
        }
      }
    }
  }

  function renderWidget(target: string, controller: Controller, device: Device) {
    const definition = resolveDefinition(registry, device);
    return (
      <DeviceWidget definition={definition} view={viewFor(target, controller, device)}
        name={device.name} size={effectiveSize(definition, chosenSize(target, device.id))} editing={editingLayout}
        onSizeChange={next => changeSize(target, device, next)}
        onOpen={() => navigate(deviceHash(target, device.id))}
        // Device settings, rename and delete change the device for everyone: admins only.
        onSettings={isAdmin ? () => navigate(deviceHash(target, device.id, 'settings')) : undefined}
        onRename={isAdmin ? () => renameTile(target, device) : undefined}
        onLabels={isAdmin && dataSource.setDeviceLabels ? () => setLabelling({ target, device: deviceOf(target, device) }) : undefined}
        onDelete={isAdmin ? () => setToDelete({ kind: 'device', target, id: realDeviceId(device), name: deviceOf(target, device).name }) : undefined}
        onHandOver={handOverAction(target, controller, device)} />
    );
  }

  /** A Screen tile's widget, as the user sees the device now; null when they may not see it (any more). */
  function screenTile(tile: ScreenTile, editing: boolean) {
    if (tile.target === SCREEN_TARGET) return tile.device_id === 'clock' ? <ClockTile size={tile.size} /> : null;
    const group = groups.find(item => item.target === tile.target);
    const edge = state?.edges.find(item => item.id === tile.target);
    const [base, channel] = tile.device_id.split('#');
    const device = edge?.devices.find(item => item.id === base);
    if (!group || !device) return null;
    // One channel of a device: as its own tile on a split dashboard (a channel the user may not see is not there).
    const shown = channel ? splitChannels([{ ...device, split: true } as Device]).find(item => item.id === tile.device_id) : device;
    if (!shown) return null;
    const definition = resolveDefinition(registry, shown);
    return (
      <DeviceWidget definition={definition} view={viewFor(tile.target, group, shown)} name={shown.name}
        size={effectiveSize(definition, tile.size)} editing={editing} bare onSizeChange={() => undefined} onOpen={() => undefined} />
    );
  }

  /** Every device the user sees, by its API id, for the API page's choice. */
  const apiDevices: ApiDeviceOption[] = useMemo(() => (state?.edges ?? []).flatMap(edge => {
    const location = groups.find(item => item.target === edge.id)?.name ?? edge.id;
    return edge.devices.map(device => ({ id: apiDeviceId(edge.id, device.id), name: device.name, location }));
  }).sort((a, b) => a.location.localeCompare(b.location) || a.name.localeCompare(b.name)), [state, groups]);

  /** What the user can put on a Screen: every device they see, and each channel of a multi-channel one. */
  const screenOptions: ScreenDeviceOption[] = useMemo(() => (state?.edges ?? []).flatMap(edge => {
    const location = groups.find(item => item.target === edge.id)?.name ?? edge.id;
    return edge.devices.flatMap(device => {
      const option = (shown: Device, name: string): ScreenDeviceOption => {
        const definition = resolveDefinition(registry, shown);
        const channels = (shown as { channels?: { capabilities?: { type: string; options?: { supported?: unknown } }[] }[] }).channels ?? [];
        const camera = channels.some(channel => (channel.capabilities ?? []).some(item => item.type === 'camera'
          && Array.isArray(item.options?.supported) && (item.options!.supported as string[]).includes('stream')));
        return { target: edge.id, device_id: shown.id, name, location, sizes: availableSizes(definition), defaultSize: definition.defaultSize,
          camera };
      };
      const channels = (device as { channels?: { index: number; name?: string | null }[] }).channels;
      const own = [option(device, device.name)];
      if (!Array.isArray(channels) || channels.length < 2) return own;
      return [...own, ...splitChannels([{ ...device, split: true } as Device]).map(shown =>
        option(shown, st('channel', { device: device.name, channel: channels.find(item => item.index === shown.channel_index)?.name ?? `${shown.channel_index}.` })))];
    });
  }), [state, groups, st]);

  /** Admins: a paired machine's controller that never reported in (its installation is the next step). */
  function needsInstall(controller: Controller) {
    return isAdmin && !!controller.real && controller.created_in_ui && !controller.online && !controller.last_seen
      && !!dataSource.newPairingCode;
  }

  /** Renaming a tile: a device's name, or on a channel's own tile the channel's (in the tags-and-channels dialog). */
  function renameTile(target: string, device: Device) {
    if (device.parent_id && dataSource.setDeviceLabels) setLabelling({ target, device: deviceOf(target, device) });
    else editDevice(target, device);
  }

  function handOverAction(target: string, controller: Controller, device: Device) {
    return isAdmin && device.real && dataSource.previewHandover
      ? () => setHandingOver({ target, deviceId: realDeviceId(device), deviceName: deviceOf(target, device).name, sourceName: controller.name })
      : undefined;
  }

  function renderLocation(group: Group, devices: Device[], dragHandle?: ReactNode) {
    return (
      <ControllerSurface key={group.target} controller={group} target={group.target} title={group.name}
        devices={devices} dragHandle={dragHandle}
        hiddenCount={hideSimulated && !activeTag ? devicesOf(group).length - devices.length : 0}
        onOpen={() => navigate(CONTROLLER_ROUTE + encodeURIComponent(group.target))}
        onRename={isAdmin ? () => editController(group) : undefined}
        onDelete={isAdmin ? () => setToDelete({ kind: 'controller', id: group.id, name: group.name }) : undefined}
        onAddDevice={isAdmin && dataSource.discoverDevices
          ? () => setAddingTo({ target: group.target, name: group.name }) : undefined}
        onInstall={needsInstall(group) ? () => setPairFor({ id: group.id, name: group.name }) : undefined}
        renderDevice={(device, target, controller) => {
          const size = effectiveSize(resolveDefinition(registry, device), chosenSize(target, device.id));
          const widget = renderWidget(target, controller, device);
          return editingLayout
            ? <SortableWidget key={device.id} target={target} deviceId={device.id} name={device.name} size={size}>{widget}</SortableWidget>
            : <WidgetCell key={device.id} size={size}>{widget}</WidgetCell>;
        }} />
    );
  }

  const onAdminPage = route?.page === 'admin';
  const onAutomationPage = route?.page === 'automation';
  const adminLabel = state?.requests_pending ? at('adminPanelPending', { count: state.requests_pending }) : at('adminPanelLabel');
  const adminBadge = <Badge color="warning" badgeContent={state?.requests_pending ?? 0}><AdminPanelSettingsOutlined /></Badge>;

  let content: ReactNode;
  if (resetToken && dataSource.resetPassword) {
    // A password reset link: the new password, then sign-in (the session, if any, ended with it).
    content = <ResetPasswordPage token={resetToken} onReset={(token, password) => dataSource.resetPassword!(token, password)}
      onDone={() => {
        history.replaceState(null, '', location.pathname + location.search);
        setResetToken(null);
        setLoggedIn(false);
        setAuthMode('login');
      }} />;
  } else if (settingUp) {
    const own = groups[0];
    content = <SetupWizard accountMade={loggedIn} onAccount={setUp} homeName={own?.name}
      onHomeName={own && dataSource.renameController ? name => dataSource.renameController!(own.id, name) : undefined}
      onFindDevices={own ? () => { setSettingUp(false); setAddingTo({ target: own.target, name: own.name }); } : undefined}
      importer={own ? { api: dataSource, target: own.target } : undefined}
      onAlreadySetUp={() => setSettingUp(false)} onDone={() => setSettingUp(false)} />;
  } else if (!loggedIn && setup === undefined) {
    content = null;
  } else if (!loggedIn) {
    content = <AuthPage installed={setup?.installed} mode={authMode} onModeChange={changeAuthMode} onLogin={signIn} onRegister={register}
      onForgot={dataSource.forgotPassword ? (email, language) => dataSource.forgotPassword!(email, language) : undefined} />;
  } else if (!account) {
    content = <Typography>{t('loading')}</Typography>;
  } else if (route?.page === 'aiSignIn') {
    content = <AiSignInPage api={dataSource} id={route.id} onBack={goHome} />;
  } else if (route?.page === 'screens') {
    const screens = route.screens;
    content = screens.view === 'list' ? (
      <ScreensPage api={dataSource} refreshKey={refreshKey} onBack={goHome} onNavigate={openFromList} isAdmin={isAdmin} />
    ) : screens.view === 'edit' ? (
      <ScreenEditorPage api={dataSource} id={screens.id} refreshKey={refreshKey} options={screenOptions} renderTile={screenTile}
        onBack={() => backToList(() => navigate(SCREENS_ROUTE))} />
    ) : (
      <ScreenKioskPage api={dataSource} id={screens.id} refreshKey={refreshKey} renderTile={screenTile}
        onExit={() => backToList(() => navigate(SCREENS_ROUTE))} />
    );
  } else if (route?.page === 'api') {
    content = <ApiDocsPage device={route.device} devices={apiDevices} onBack={goBack} onNavigate={navigate}
      onTokens={() => navigate(SETTINGS_ROUTE)} />;
  } else if (route?.page === 'settings') {
    content = <SettingsPage api={dataSource} account={account} refreshKey={refreshKey} onBack={goBack}
      onRequestAccess={() => openRequest()} />;
  } else if (route?.page === 'automation') {
    content = <AutomationPage api={dataSource} view={route.view} state={state} isAdmin={isAdmin} refreshKey={refreshKey}
      onNavigate={hash => { location.hash = hash; }} onBack={goBack} />;
  } else if (route?.page === 'admin') {
    content = isAdmin ? (
      <AdminPage api={dataSource} route={route.admin} account={account} refreshKey={refreshKey}
        onNavigate={hash => { location.hash = hash; }} onBack={goBack} aiStopped={aiState?.stopped ?? null}
        satellites={state?.satellites} rooms={knownTags} />
    ) : (
      <Stack spacing={2} alignItems="flex-start">
        <Typography variant="h5" component="h1">{at('errorForbidden')}</Typography>
        <Button variant="outlined" onClick={goBack}>{t('backToOverview')}</Button>
      </Stack>
    );
  } else if (route?.page === 'controller') {
    const group = groups.find(item => item.target === route.target);
    content = group ? (
      <ControllerFullView controller={group} name={group.name}
        devices={devicesOf(group)} definitionOf={device => resolveDefinition(registry, device)}
        onBack={goBack} onOpenDevice={deviceId => navigate(deviceHash(group.target, deviceId))}
        onRename={isAdmin ? () => editController(group) : undefined}
        onDelete={isAdmin ? () => setToDelete({ kind: 'controller', id: group.id, name: group.name }) : undefined}
        onAddDevice={isAdmin && dataSource.discoverDevices
          ? () => setAddingTo({ target: group.target, name: group.name }) : undefined}
        onEditLocation={isAdmin && dataSource.setControllerLocation
          ? () => setEdit({ target: group.target, id: group.id, kind: 'location', label: pt('location'), value: group.location ?? '' })
          : undefined}
        extra={isAdmin ? (
          <>
            {state?.cluster && <CentralRoleCard controller={group} name={group.name} cluster={state.cluster} api={dataSource} onNotice={setNotice} />}
            <ControllerRunLog target={group.target} online={group.online} api={dataSource} />
            {group.real && group.created_in_ui && dataSource.newPairingCode && (
              <InstallCard online={group.online} onOpen={() => setPairFor({ id: group.id, name: group.name })} />
            )}
          </>
        ) : undefined} />
    ) : (
      <Stack spacing={2} alignItems="flex-start">
        <Typography variant="h5" component="h1">{state ? t('notFound') : t('loading')}</Typography>
        {state && <Button variant="outlined" onClick={goBack}>{t('backToOverview')}</Button>}
      </Stack>
    );
  } else if (route?.page === 'device') {
    content = fullView ? (
      <DeviceFullView definition={resolveDefinition(registry, fullView.device)}
        view={viewFor(fullView.group.target, fullView.group, fullView.device)}
        name={fullView.device.name} locationName={fullView.group.name} onBack={goBack}
        loadAnalytics={loadAnalytics}
        settings={isAdmin ? settingsApi : undefined} tab={route?.page === 'device' ? route.tab : undefined} onTabChange={changeTab}
        loadDiagnostics={isAdmin && fullView.device.real && dataSource.getDeviceDiagnostics
          ? () => dataSource.getDeviceDiagnostics!(fullView.group.target, realDeviceId(fullView.device)) : undefined}
        onRename={isAdmin ? () => renameTile(fullView.group.target, fullView.device) : undefined}
        onLabels={isAdmin && dataSource.setDeviceLabels
          ? () => setLabelling({ target: fullView.group.target, device: deviceOf(fullView.group.target, fullView.device) }) : undefined}
        onDelete={isAdmin ? () => setToDelete({ kind: 'device', target: fullView.group.target, id: realDeviceId(fullView.device), name: deviceOf(fullView.group.target, fullView.device).name }) : undefined}
        onHandOver={handOverAction(fullView.group.target, fullView.group, fullView.device)}
        onApi={() => navigate(`${API_ROUTE}/${encodeURIComponent(apiDeviceId(fullView.group.target, realDeviceId(fullView.device)))}`)}
        onRequestControl={!isAdmin ? () => openRequest({ target: fullView.group.target, deviceId: realDeviceId(fullView.device), level: 'control' }) : undefined} />
    ) : (
      <Stack spacing={2} alignItems="flex-start">
        <Typography variant="h5" component="h1">{state ? t('notFound') : t('loading')}</Typography>
        {state && <Button variant="outlined" onClick={goBack}>{t('backToOverview')}</Button>}
      </Stack>
    );
  } else {
    content = (
      <>
        {editingLayout ? (
          // While the layout is edited, a distinct sticky banner replaces the page heading; the app bar stays.
          <Card elevation={4} sx={{ position: 'sticky', top: { xs: 56, sm: 64 }, zIndex: 'appBar', mb: 3, px: 2, py: 1.25,
            display: 'flex', alignItems: 'center', gap: 1.5, bgcolor: 'primary.main', color: 'primary.contrastText' }}>
            <DashboardCustomizeOutlined />
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography variant="h6" component="h1" noWrap sx={{ lineHeight: 1.2 }}>{t('editLayoutLabel')}</Typography>
              <Typography variant="body2" noWrap sx={{ opacity: 0.9 }} title={t('editingHint')}>
                {narrow ? t('editingShort') : `${t('editingShort')} ${t('editingHint')}`}
              </Typography>
            </Box>
            <Button variant="contained" color="inherit" onClick={() => setEditingLayout(false)}
              sx={{ color: 'primary.main', bgcolor: 'common.white', '&:hover': { bgcolor: 'grey.100' }, flexShrink: 0 }}>
              {t('done')}
            </Button>
          </Card>
        ) : (
          <>
          <BlockedAutomations items={state?.blocked_automations} onOpen={() => navigate(AUTOMATIONS_ROUTE)} />
          {/* While the system updates, its controllers restart on purpose: the update bar lists who is not back yet. */}
          {!['updating', 'finishing'].includes(state?.software?.update?.state ?? '') && (
            <ControllerAlerts controllers={groups} cluster={state?.cluster} isAdmin={isAdmin}
              onOpen={target => navigate(CONTROLLER_ROUTE + encodeURIComponent(target))} />
          )}
          <Box mb={3} sx={{ display: 'flex', alignItems: 'flex-start', gap: 1, flexWrap: 'wrap' }}>
            {/* On a phone the title has its own row: the buttons go under it. */}
            <Box sx={{ flex: { xs: '1 0 100%', sm: 1 }, minWidth: 0 }}>
              <Typography variant="h4" component="h1">{t('overview')}</Typography>
              {state && <Typography color="text.secondary" aria-live="polite">{summary}</Typography>}
            </Box>
            <Stack direction="row" spacing={1} sx={{ flexShrink: 0, pt: { sm: 0.5 } }}>
              {groups.length > 0 && (
                <ToggleButtonGroup exclusive size="small" value={overviewView} aria-label={t('viewLabel')}
                  onChange={(_, next: 'cards' | 'map' | null) => { if (next && next !== overviewView) changeView(next); }}>
                  <ToggleButton value="cards" aria-label={t('viewCards')} sx={{ px: narrow ? 1 : 1.5, gap: 0.75 }}>
                    <GridViewOutlined fontSize="small" />{!narrow && t('viewCards')}
                  </ToggleButton>
                  <ToggleButton value="map" aria-label={t('viewMap')} sx={{ px: narrow ? 1 : 1.5, gap: 0.75 }}>
                    <HubOutlined fontSize="small" />{!narrow && t('viewMap')}
                  </ToggleButton>
                </ToggleButtonGroup>
              )}
              {anySimulated && (
                // Only when there are simulated devices: hide or show them (the controllers stay).
                <Tooltip title={hideSimulated ? t('showSimulatedLabel') : t('hideSimulatedLabel')}>
                  <ToggleButton value="simulated" size="small" selected={hideSimulated} data-testid="hide-simulated"
                    aria-label={hideSimulated ? t('showSimulatedLabel') : t('hideSimulatedLabel')}
                    onChange={() => setHideSimulated(!hideSimulated)} sx={{ px: 1, gap: 0.5 }}>
                    <ScienceOutlined fontSize="small" color={hideSimulated ? 'disabled' : 'info'} />
                    {hideSimulated ? <VisibilityOffOutlined fontSize="small" /> : <VisibilityOutlined fontSize="small" />}
                  </ToggleButton>
                </Tooltip>
              )}
              {groups.length > 0 && overviewView === 'cards' && (narrow
                ? <Tooltip title={t('editLayoutLabel')}><IconButton aria-label={t('editLayoutLabel')} onClick={() => setEditingLayout(true)}><DashboardCustomizeOutlined /></IconButton></Tooltip>
                : <Button variant="outlined" startIcon={<DashboardCustomizeOutlined />} aria-label={t('editLayoutLabel')} onClick={() => setEditingLayout(true)}>{t('editLayout')}</Button>)}
              {isAdmin && (narrow
                ? <Tooltip title={t('addControllerLabel')}><IconButton color="primary" aria-label={t('addControllerLabel')} onClick={() => setAddOpen(true)}><Add /></IconButton></Tooltip>
                : <Button variant="contained" startIcon={<Add />} aria-label={t('addControllerLabel')} onClick={() => setAddOpen(true)}>{t('addController')}</Button>)}
              {!isAdmin && groups.length > 0 && (narrow
                ? <Tooltip title={at('requestAccess')}><IconButton color="primary" aria-label={at('requestAccess')} onClick={() => openRequest()}><KeyOutlined /></IconButton></Tooltip>
                : <Button variant="outlined" startIcon={<KeyOutlined />} onClick={() => openRequest()}>{at('requestAccess')}</Button>)}
            </Stack>
          </Box>
          </>
        )}
        {!editingLayout && (
          <TagBar tags={knownTags} selected={activeTag} onSelect={setTagFilter}
            count={activeTag ? groups.reduce((sum, group) => sum + shownDevices(group).length, 0) : 0}
            onSwitchAll={activeTag && groups.some(group => shownDevices(group).some(device => isAdmin || device.access === 'control'))
              ? on => switchTag(activeTag, on) : undefined} />
        )}
        {editingLayout ? (
          <LayoutEditor
            locations={groups.map(group => ({ target: group.target, name: group.name, deviceIds: devicesOf(group).map(device => device.id) }))}
            renderWidget={(target, deviceId) => {
              const group = groups.find(item => item.target === target);
              const device = group?.devices.find(item => item.id === deviceId);
              return group && device ? renderWidget(target, group, device) : null;
            }}
            renderLocation={(location, handle) => {
              const group = groups.find(item => item.target === location.target)!;
              const devices = location.deviceIds.map(id => group.devices.find(device => device.id === id)).filter((device): device is Device => !!device);
              return renderLocation(group, devices, handle);
            }}
            onSaveLocations={saveLocationOrder}
            onSaveDevices={saveDeviceOrder} />
        ) : overviewView === 'map' && groups.length > 0 ? (
          <Suspense fallback={(
            <Stack direction="row" spacing={1.5} alignItems="center" sx={{ py: 6, justifyContent: 'center', color: 'text.secondary' }}>
              <CircularProgress size={20} /><Typography>{t('mapLoading')}</Typography>
            </Stack>
          )}>
            <NetworkMap
              groups={groups.map(group => ({ target: group.target, controller: group, devices: shownDevices(group),
                // A simulated controller without "(mock)" in its name here too (its node is a flask already).
                name: (group as { system?: { simulated?: boolean } }).system?.simulated ? group.name.replace(/\s*\(mock\)\s*$/i, '') : group.name }))}
              definitionOf={device => resolveDefinition(registry, device)}
              statusOf={(group, device) => {
                const view = viewFor(group.target, group.controller, device);
                return { online: view.online, pending: !!view.pending };
              }}
              onOpenDevice={(target, deviceId) => navigate(deviceHash(target, deviceId))}
              onOpenController={target => {
                // A machine not installed yet opens its installer: its full view would have nothing yet.
                const group = groups.find(item => item.target === target);
                if (group && needsInstall(group)) setPairFor({ id: group.id, name: group.name });
                else navigate(CONTROLLER_ROUTE + encodeURIComponent(target));
              }} />
          </Suspense>
        ) : groups.map(group => {
          const devices = shownDevices(group);
          return activeTag && !devices.length ? null : renderLocation(group, devices);
        })}
        {state && groups.length === 0 && !isAdmin && (
          <Card component="section" aria-label={at('noAccessTitle')} sx={{ p: { xs: 3, sm: 4 }, textAlign: 'center' }}>
            <KeyOutlined color="primary" sx={{ fontSize: 48 }} />
            <Typography variant="h5" component="h2" mt={1}>{at('noAccessTitle')}</Typography>
            <Typography color="text.secondary" sx={{ maxWidth: 520, mx: 'auto', mt: 1 }}>{at('noAccessText')}</Typography>
            {!!state.requests_pending && (
              <Typography color="warning.main" mt={1}>{at('noAccessPending', { count: state.requests_pending })}</Typography>
            )}
            <Button variant="contained" startIcon={<KeyOutlined />} onClick={() => openRequest()} sx={{ mt: 2 }}>{at('requestAccess')}</Button>
          </Card>
        )}
      </>
    );
  }

  // A Screen in kiosk mode is the whole page: no app bar behind it (not even for the keyboard or a screen reader).
  const kiosk = loggedIn && route?.page === 'screens' && route.screens.view === 'show';

  // A new home's wizard is alone on the page: nothing else can be opened until it is done.
  const inside = loggedIn && !settingUp;
  return (
    <I18nProvider language={language} onLanguageChange={changeLanguage}>
      <Box minHeight="100vh" sx={{
        bgcolor: 'background.default',
        // Layout editing looks like a design surface: a dotted grid behind the locations.
        ...(editingLayout && {
          backgroundImage: 'radial-gradient(rgba(78, 115, 100, 0.28) 1.2px, transparent 1.2px)',
          backgroundSize: '18px 18px',
        }),
      }}>
        {!kiosk && <AppBar position="sticky" color="inherit" elevation={0} sx={{ borderBottom: 1, borderColor: 'divider', bgcolor: 'background.paper' }}>
          {/* The system update: fixed at the very top of every page, for everyone signed in. */}
          {loggedIn && <UpdateBanner update={state?.software?.update} connection={connection} />}
          {/* Turned-on plugins the central lacks: everyone sees what is not available and why. */}
          {loggedIn && <PluginBanner notice={state?.plugin_notice} admin={state?.account?.role === 'admin'} onOpen={() => navigate(ADMIN_PLUGINS_ROUTE)} />}
          <Toolbar sx={{ gap: narrow ? 0.25 : 1 }}>
            {loggedIn ? (
              // The logo leads home from every page.
              <ButtonBase onClick={() => { setEditingLayout(false); goHome(); }} aria-label={t('homeLabel')}
                sx={{ borderRadius: 1, px: 0.5, mx: -0.5 }}>
                <AppLogo size={narrow ? 17 : 20} />
              </ButtonBase>
            ) : <AppLogo size={narrow ? 17 : 20} />}
            {!tiny && setup !== undefined && !setup?.installed && <Tooltip title={t('devNotice')} describeChild>
              <Chip size="small" color="warning" variant="outlined" label={narrow ? t('devShort') : t('devLong')} aria-label={t('devNotice')} />
            </Tooltip>}
            <Box sx={{ flex: 1 }} />
            {/* On a phone these are in the bottom bar (PhoneNav). */}
            {inside && account && dataSource.listScreens && (narrow ? null : (
              <Button aria-current={route?.page === 'screens' ? 'page' : undefined} onClick={() => navigate(SCREENS_ROUTE)}
                color={route?.page === 'screens' ? 'primary' : 'inherit'} variant={route?.page === 'screens' ? 'contained' : 'text'} disableElevation
                startIcon={<DashboardCustomizeOutlined />}>{st('navLabel')}</Button>
            ))}
            {inside && account && (narrow ? null : (
              <Button aria-current={onAutomationPage ? 'page' : undefined} onClick={() => navigate(SCENES_ROUTE)}
                color={onAutomationPage ? 'primary' : 'inherit'} variant={onAutomationPage ? 'contained' : 'text'} disableElevation
                startIcon={<AutoModeOutlined />}>{ut('navLabel')}</Button>
            ))}
            {loggedIn && isAdmin && (narrow ? null : (
              <Button aria-label={adminLabel} aria-current={onAdminPage ? 'page' : undefined} onClick={() => navigate(ADMIN_ROUTE)}
                color={onAdminPage ? 'primary' : 'inherit'} variant={onAdminPage ? 'contained' : 'text'} disableElevation
                startIcon={adminBadge} sx={{ mr: 0.5, '& .MuiButton-startIcon': { mr: 1.25 } }}>
                {at('adminPanel')}
              </Button>
            ))}
            {loggedIn && <VoiceIndicator voice={state?.voice} admin={state?.account?.role === 'admin'}
              onMute={dataSource.setVoiceMuted ? muted => void dataSource.setVoiceMuted!(muted).catch(reason => setError(describe(reason))) : undefined} />}
            {loggedIn && <SatelliteIndicator satellites={state?.satellites}
              onMute={dataSource.setSatelliteMuted ? (muted, id) => void dataSource.setSatelliteMuted!(muted, id).catch(reason => setError(describe(reason))) : undefined} />}
            {loggedIn && state?.notifications && (
              <NotificationBell notifications={state.notifications} onNavigate={hash => (hash ? navigate(hash) : goHome())}
                onRead={ids => void dataSource.markNotificationsRead(ids).catch(reason => setError(describe(reason)))} />
            )}
            {inside && account
              ? <AccountMenu account={account} onSettings={() => navigate(SETTINGS_ROUTE)} onLogout={logout} />
              : !loggedIn && <GuestMenu />}
          </Toolbar>
        </AppBar>}
        {kiosk ? content : (
          <Container maxWidth="lg" sx={{ py: { xs: 2, sm: 4 }, pb: narrow && inside && account ? 11 : undefined }}>
            {/* While an update restarts the central, the update bar says so instead. */}
            {loggedIn && !(state?.software?.update && state.software.update.state !== 'done') && <ConnectionBanner status={connection} />}
            {error && <Alert severity="error" onClose={() => setError('')} sx={{ mb: 2 }}>{error}</Alert>}
            {content}
          </Container>
        )}
        {/* A phone: the pages in a bottom bar (the header keeps the bell and the account), easy to reach with a thumb. */}
        {!kiosk && narrow && inside && account && (
          <Paper elevation={0} sx={{ position: 'fixed', left: 0, right: 0, bottom: 0, zIndex: theme => theme.zIndex.appBar,
            borderTop: 1, borderColor: 'divider', pb: 'env(safe-area-inset-bottom)' }}>
            <BottomNavigation showLabels value={route?.page === 'screens' ? 'screens' : onAutomationPage ? 'automations' : onAdminPage ? 'admin' : route ? '' : 'home'}
              onChange={(_, next: string) => next === 'home' ? (setEditingLayout(false), goHome())
                : navigate(next === 'screens' ? SCREENS_ROUTE : next === 'automations' ? SCENES_ROUTE : ADMIN_ROUTE)}>
              <BottomNavigationAction value="home" label={t('overview')} icon={<HomeOutlined />} />
              {dataSource.listScreens && <BottomNavigationAction value="screens" label={st('navLabel')} icon={<DashboardCustomizeOutlined />} />}
              <BottomNavigationAction value="automations" label={ut('navLabel')} icon={<AutoModeOutlined />} />
              {isAdmin && <BottomNavigationAction value="admin" label={at('adminPanel')} aria-label={adminLabel} icon={adminBadge} />}
            </BottomNavigation>
          </Paper>
        )}
        <Snackbar open={!!notice} autoHideDuration={6000} onClose={() => setNotice('')} message={notice}
          anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }} />
        {addingTo && (
          <AddDeviceDialog open target={addingTo.target} controllerName={addingTo.name} api={dataSource}
            onClose={() => setAddingTo(undefined)} onNotice={setNotice}
            onHandOverHere={dataSource.previewHandover ? device => {
              const source = groups.find(item => item.target === device.managed_by!.target);
              setHandingOver({ target: device.managed_by!.target, deviceId: device.managed_by!.device_id,
                deviceName: source?.devices.find(item => item.id === device.managed_by!.device_id)?.name ?? device.name ?? '',
                sourceName: device.managed_by!.name, preferred: addingTo.target });
              setAddingTo(undefined);
            } : undefined} />
        )}
        {labelling && (
          <LabelsDialog target={labelling.target} device={labelling.device} knownTags={knownTags} api={dataSource}
            onClose={() => setLabelling(undefined)} onSaved={() => setLabelling(undefined)} />
        )}
        {handingOver && (
          <HandoverDialog open target={handingOver.target} deviceId={handingOver.deviceId} deviceName={handingOver.deviceName}
            sourceName={handingOver.sourceName} preferred={handingOver.preferred} api={dataSource} onClose={() => setHandingOver(undefined)}
            onDone={(text, newTarget) => {
              const { target, deviceId } = handingOver;
              setHandingOver(undefined);
              setNotice(text);
              // The full view follows the device to its new controller (its id stays the same).
              if (route?.page === 'device' && route.target === target && route.deviceId === deviceId) {
                history.replaceState(history.state, '', deviceHash(newTarget, deviceId, route.tab));
                setRoute(readRoute());
              }
            }} />
        )}
        {loggedIn && (
          <AccessRequestDialog open={!!requestDialog} api={dataSource} state={state} preset={requestDialog?.preset}
            onClose={() => setRequestDialog(undefined)} onSent={setNotice} />
        )}
        <Dialog open={!!edit} onClose={() => setEdit(undefined)} fullWidth maxWidth="xs"
          PaperProps={{
            component: 'form',
            onSubmit: (event: FormEvent) => {
              event.preventDefault();
              if (!edit) return;
              const current = edit;
              // Errors are shown inside the dialog (not behind it), keeping the typed name.
              setBusy(true);
              setEditError('');
              void (current.kind === 'location' && dataSource.setControllerLocation
                ? dataSource.setControllerLocation(current.id, current.value)
                : current.id === current.target
                  ? dataSource.renameController(current.id, current.value)
                  : dataSource.renameDevice(current.target, current.id, current.value))
                .then(() => setEdit(undefined), reason => setEditError(describe(reason)))
                .finally(() => setBusy(false));
            },
          }}>
          <DialogTitle>{edit?.kind === 'location' ? edit.label : t('rename')}</DialogTitle>
          <DialogContent>
            {editError && <Alert severity="error" sx={{ mb: 1 }}>{editError}</Alert>}
            <TextField autoFocus fullWidth margin="dense" label={edit?.label} value={edit?.value ?? ''}
              onChange={event => setEdit(current => current ? { ...current, value: event.target.value } : current)} />
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setEdit(undefined)}>{t('cancel')}</Button>
            <Button type="submit" variant="contained" disabled={busy || (edit?.kind !== 'location' && !edit?.value.trim())}>{t('save')}</Button>
          </DialogActions>
        </Dialog>
        <Dialog open={!!toDelete} onClose={() => setToDelete(undefined)} fullWidth maxWidth="xs">
          <DialogTitle>{t('deleteTitle')}</DialogTitle>
          <DialogContent>
            <DialogContentText>
              {toDelete && t(toDelete.kind === 'controller' ? 'deleteControllerConfirm' : 'deleteDeviceConfirm', { name: toDelete.name })}
            </DialogContentText>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setToDelete(undefined)}>{t('cancel')}</Button>
            <Button color="error" variant="contained" disabled={busy} onClick={() => {
              if (!toDelete) return;
              const request = toDelete;
              setToDelete(undefined);
              void perform(async () => {
                if (request.kind === 'controller') await dataSource.deleteController(request.id);
                else await dataSource.deleteDevice(request.target, request.id);
              });
            }}>{t('delete')}</Button>
          </DialogActions>
        </Dialog>
        <AddControllerDialog open={addOpen} api={dataSource} controllers={state?.edges ?? []} onClose={() => setAddOpen(false)}
          onAddSimulated={name => dataSource.addController(name)} />
        <AddControllerDialog open={!!pairFor} pairFor={pairFor} api={dataSource} controllers={state?.edges ?? []}
          onClose={() => setPairFor(undefined)} onAddSimulated={name => dataSource.addController(name)} />
        {/* The assistant in the corner of every page (not on a Screen shown full screen). */}
        {/* What the user's AI asks for approval, on every page (not on a Screen shown full screen). */}
        {loggedIn && !kiosk && aiState && (
          <AiApprovals approvals={aiState.approvals ?? []} stopped={aiState.stopped ?? null} api={dataSource}
            onNavigate={hash => { location.hash = hash; }} assistantOpen={assistantOpen} />
        )}
        {inside && !kiosk && account && dataSource.assist && (
          <AssistantWidget api={dataSource} userId={account.id} onNavigate={hash => { location.hash = hash; }}
            onOpenChange={setAssistantOpen} wokeAt={state?.voice?.woke_at} />
        )}
      </Box>
    </I18nProvider>
  );
}
