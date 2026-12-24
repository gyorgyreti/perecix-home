import { LoopChips, useLoopGuard } from './LoopGuard';
import { useScheduleText, WeekHoursGrid } from './WeekHoursGrid';
import { Alert, Autocomplete, Box, Button, Card, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, Divider, FormControlLabel, IconButton, ListItemIcon, ListItemText, ListSubheader, Menu, MenuItem, Radio, RadioGroup, Snackbar, Stack, Switch, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography, useMediaQuery } from '@mui/material';
import { useTheme } from '@mui/material/styles';
import Add from '@mui/icons-material/Add';
import AccessTimeOutlined from '@mui/icons-material/AccessTimeOutlined';
import CheckCircleOutline from '@mui/icons-material/CheckCircleOutline';
import CloudOffOutlined from '@mui/icons-material/CloudOffOutlined';
import DeveloperBoardOutlined from '@mui/icons-material/DeveloperBoardOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EditOutlined from '@mui/icons-material/EditOutlined';
import ErrorOutline from '@mui/icons-material/ErrorOutline';
import NotificationsActiveOutlined from '@mui/icons-material/NotificationsActiveOutlined';
import SensorsOutlined from '@mui/icons-material/SensorsOutlined';
import PlayArrow from '@mui/icons-material/PlayArrow';
import WbTwilightOutlined from '@mui/icons-material/WbTwilightOutlined';
import { ApiError, capabilityMessages, driverLabel, driverValueLabels, quoted, useI18n, useMessages } from '@george-home/shared-ui';
import { ClimatePicker } from '@george-home/climate';
import { SwingPicker } from '@george-home/baby-swing';

// An air conditioner's settings an automation may give besides its mode and target (shown as "+n settings").
const CLIMATE_SETTINGS = ['fan_mode', 'swing_mode', 'swing_horizontal_mode', 'preset_mode', 'display_light', 'quiet',
  'fresh_air', 'xfan', 'ionizer'] as const;
// A baby swing's settings an automation may give while it runs (it never switches it on or starts it: safety).
const SWING_SETTINGS = ['pattern', 'speed', 'sound', 'track', 'moving'] as const;
import { Fragment, useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { automationMessages } from '../automationMessages';
import { aiMessages } from '../aiMessages';
import { approvalText } from './AiApprovals';
import AutoAwesomeOutlined from '@mui/icons-material/AutoAwesomeOutlined';
import type {
  AdminUser, AiApproval, Automation, AutomationAction, AutomationInput, AutomationRun, AutomationsData, AutomationTrigger,
  CatalogController, CentralApi, DesiredState, DeviceAction, RunResult, Scene, SceneAction, SceneInput, SettableFeature, SettingAction, SystemProperty,
  TagAction, TriggerProperty, WatchableReading, WeekSchedule, ActionArgument,
} from '../data/api';
import { useAccountText } from './accountUi';

type Key = keyof typeof automationMessages.hu;
const CONTROLLABLE = ['lamp', 'switch', 'tv', 'media_player', 'climate', 'baby_swing', 'key_finder'];  // a key finder: its beep
const SOUNDS = ['doorbell', 'notify', 'alarm'] as const;
const PROPERTIES: Record<TriggerProperty, { bool: boolean; kinds: string[] | null }> = {
  on: { bool: true, kinds: ['lamp', 'switch', 'tv', 'media_player', 'climate', 'baby_swing'] },
  room_temperature_c: { bool: false, kinds: ['climate'] },
  online: { bool: true, kinds: null },
  brightness: { bool: false, kinds: ['lamp', 'switch'] },  // a switch-kind device only when it is a light (`dimmable`)
  temperature_c: { bool: false, kinds: ['weather_station'] },
  humidity_percent: { bool: false, kinds: ['weather_station'] },
  pressure_hpa: { bool: false, kinds: ['weather_station'] },
  wind_speed_kmh: { bool: false, kinds: ['weather_station'] },
  rainfall_mm_per_hour: { bool: false, kinds: ['weather_station'] },
  power_w: { bool: false, kinds: ['switch'] },  // only plugs that measure it (see `metered`)
  in_range: { bool: true, kinds: ['key_finder'] },  // keys left behind: out of the controller's range
};
const ALL_DAYS = [0, 1, 2, 3, 4, 5, 6];
/** A controller's health values: threshold range and the usual alert direction and value. */
const SYSTEM_PROPERTIES: Record<SystemProperty, { min: number; max: number; operator: 'gt' | 'lt'; value: number }> = {
  cpu_temp_c: { min: -40, max: 150, operator: 'gt', value: 75 },
  disk_free_percent: { min: 0, max: 100, operator: 'lt', value: 10 },
};
/** Controllers with a machine of their own. */
const machines = (catalog: CatalogController[]) => catalog;
const deviceKey = (target: string, deviceId: string) => `${target}|${deviceId}`;

/** Texts and helpers shared by the scene and automation screens. */
export function useAutomationText(catalog: CatalogController[], users: AdminUser[], scenes: Scene[]) {
  const t = useMessages(automationMessages);
  const { item, error: accountError } = useAccountText();
  const { locale, language } = useI18n();
  const words = useWords();

  const device = useCallback((target: string, deviceId: string) => {
    const controller = catalog.find(entry => entry.target === target);
    const found = controller?.devices.find(entry => entry.id === deviceId);
    return found ? item(target, controller?.name, found.name) : `${deviceId} ${t('sumMissing')}`;
  }, [catalog, item, t]);

  const controllerName = useCallback((target: string) => {
    const controller = catalog.find(entry => entry.target === target);
    return controller ? item(target, controller.name) : `${target} ${t('sumMissing')}`;
  }, [catalog, item, t]);

  const error = useCallback((reason: unknown) => {
    if (reason instanceof ApiError && reason.code && `err_${reason.code}` in automationMessages.hu) return t(`err_${reason.code}` as Key);
    return accountError(reason);
  }, [t, accountError]);

  /** The first field error of a refused save, in words. */
  const fieldErrors = useCallback((reason: unknown) => {
    if (!(reason instanceof ApiError) || !reason.fieldErrors) return {} as Record<string, string>;
    return Object.fromEntries(Object.entries(reason.fieldErrors).map(([field, code]) =>
      [field, `err_${code}` in automationMessages.hu ? t(`err_${code}` as Key) : code]));
  }, [t]);

  const time = useCallback((seconds: number) =>
    new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' }).format(seconds * 1000), [locale]);
  const dateTime = useCallback((seconds: number) =>
    new Intl.DateTimeFormat(locale, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(seconds * 1000), [locale]);

  const days = useCallback((list: number[]) => {
    const sorted = [...list].sort();
    if (sorted.length === 7) return t('everyDay');
    if (sorted.join() === '0,1,2,3,4') return t('weekdays');
    if (sorted.join() === '5,6') return t('weekend');
    return sorted.map(day => t(`day${day}` as Key)).join(', ');
  }, [t]);

  const stateText = useCallback((state: DesiredState) => {
    if (state.on && state.play?.url.startsWith('say:')) {
      return t('stateSay', { what: state.play.url.slice(4) }) + (state.volume !== undefined ? ` · ${state.volume}%` : '');
    }
    if (state.on && state.play) {
      const sound = state.play.url.startsWith('chime:') ? state.play.url.slice(6) : null;
      const what = state.play.title || (sound && (SOUNDS as readonly string[]).includes(sound) ? t(`sound_${sound}` as Key) : state.play.url);
      return t('statePlay', { what }) + (state.volume !== undefined ? ` · ${state.volume}%` : '');
    }
    if (state.on && SWING_SETTINGS.some(key => state[key] !== undefined)) {
      return t('swingSummary', { n: SWING_SETTINGS.filter(key => state[key] !== undefined).length + (state.volume !== undefined ? 1 : 0) });
    }
    if (state.on && (state.mode || state.target_temperature !== undefined || CLIMATE_SETTINGS.some(key => state[key] !== undefined))) {
      const more = CLIMATE_SETTINGS.filter(key => state[key] !== undefined).length;
      return [t('stateOn'), state.mode ? t(`climate_${state.mode}` as Key) : null,
        state.target_temperature !== undefined ? `${state.target_temperature} °C` : null,
        more ? t('climateMore', { n: more }) : null].filter(Boolean).join(' · ');
    }
    return !state.on ? t('stateOff') : state.brightness ? t('stateOnBrightness', { brightness: state.brightness }) : t('stateOn');
  }, [t]);

  const scheduleText = useScheduleText();
  const triggerText = useCallback((trigger: AutomationTrigger) => {
    const schedule = 'schedule' in trigger && trigger.schedule ? trigger.schedule : null;
    const onDays = (text: string) => schedule ? `${text} · ${scheduleText(schedule)}`
      : trigger.days.length === 7 ? text : text + t('sumOnDays', { days: days(trigger.days) });
    switch (trigger.type) {
      case 'time': return t('sumTime', { days: days(trigger.days), at: trigger.at });
      case 'sun': {
        const event = t(trigger.event).toLowerCase();
        const minutes = Math.abs(trigger.offset_minutes);
        const key: Key = trigger.offset_minutes === 0 ? 'sumSunAt' : trigger.offset_minutes > 0 ? 'sumSunAfter' : 'sumSunBefore';
        return t(key, { days: days(trigger.days), event, minutes });
      }
      case 'controller': {
        const text = t('sumController', { controller: controllerName(trigger.target) });
        return onDays(trigger.for_minutes ? text + t('sumFor', { minutes: trigger.for_minutes }) : text);
      }
      case 'system': {
        const text = t('sumDeviceValue', { device: controllerName(trigger.target), property: t(`sys_${trigger.property}`),
          operator: t(trigger.operator === 'lt' ? 'op_lt' : 'op_gt'), value: String(trigger.value) });
        return onDays(trigger.for_minutes ? text + t('sumFor', { minutes: trigger.for_minutes }) : text);
      }
      case 'event': {
        const channel = catalog.find(entry => entry.target === trigger.target)?.devices.find(entry => entry.id === trigger.device_id)
          ?.channels?.find(entry => entry.index === trigger.channel);
        return onDays(t('sumEvent', { device: device(trigger.target, trigger.device_id),
          button: channel?.name ?? String(trigger.channel), event: t(`ev_${trigger.event}` as Key) }));
      }
      case 'reading': {
        const found = readingOf(catalog, trigger);
        const reading = found ? readingName(found.device, found.reading, language, words, t('prop_on')) : trigger.capability;
        const value = found ? readingValueName(found.device, found.reading, trigger.value, language, t) : String(trigger.value);
        const name = device(trigger.target, trigger.device_id);
        const text = trigger.operator === 'gt' || trigger.operator === 'lt'
          ? t('sumReadingValue', { device: name, reading, operator: t(`op_${trigger.operator}`), value })
          : t(trigger.operator === 'ne' ? 'sumReadingNot' : 'sumReading', { device: name, reading, value });
        return onDays(trigger.for_minutes ? text + t('sumFor', { minutes: trigger.for_minutes }) : text);
      }
      case 'device': {
        const name = device(trigger.target, trigger.device_id);
        let text: string;
        if (trigger.property === 'on') text = t(trigger.value ? 'sumDeviceOn' : 'sumDeviceOff', { device: name });
        else if (trigger.property === 'online') text = t(trigger.value ? 'sumDeviceOnline' : 'sumDeviceOffline', { device: name });
        else if (trigger.property === 'in_range') text = t(trigger.value ? 'sumInRange' : 'sumOutOfRange', { device: name });
        else text = t('sumDeviceValue', { device: name, property: t(`prop_${trigger.property}` as Key),
          operator: t(trigger.operator === 'lt' ? 'op_lt' : 'op_gt'), value: String(trigger.value) });
        return onDays(trigger.for_minutes ? text + t('sumFor', { minutes: trigger.for_minutes }) : text);
      }
    }
  }, [t, days, device, controllerName, scheduleText, catalog, language, words]);

  const actionText = useCallback((action: AutomationAction) => {
    if (action.type === 'device') return t('sumSet', { device: device(action.target, action.device_id), state: stateText(action.state) });
    if (action.type === 'tag') return t('sumTag', { tag: action.tag, state: stateText(action.state) });
    if (action.type === 'setting') {
      const found = featureOf(catalog, action);
      const feature = found ? featureName(found.device, found.feature, language, words) : action.capability;
      if (found?.feature.kind === 'action') {
        return t('sumSetting', { device: device(action.target, action.device_id), feature,
          value: argsText(found.device, found.feature, action.args, language, t) });
      }
      if (action.property === null) return t('sumPress', { device: device(action.target, action.device_id), feature });
      return t('sumSetting', { device: device(action.target, action.device_id), feature,
        value: found ? valueName(found.device, found.feature, action.value, language, t) : String(action.value) });
    }
    if (action.type === 'scene') {
      return t('sumScene', { name: scenes.find(scene => scene.id === action.scene_id)?.name ?? t('sumMissing') });
    }
    if (action.type === 'wait') return t('sumWait', { amount: action.amount, unit: t(`unit_${action.unit}` as Key) });
    if (action.type === 'wait_until') {
      const [day, clock] = action.at.split('T');
      return t('sumWaitUntil', { at: `${day.replaceAll('-', '.')}. ${clock}` });
    }
    const who = action.recipients === 'self' ? t('sumSelf') : action.recipients === 'admins' ? t('sumAdmins')
      : action.recipients.length === 1 ? users.find(user => user.id === action.recipients[0])?.name ?? t('sumMissing')
        : t('sumUsers', { count: action.recipients.length });
    return t('sumNotify', { who });
  }, [t, device, stateText, scenes, users, catalog, language, words]);

  const resultText = useCallback((result: RunResult) => {
    const what = result.type === 'notify' ? t('resNotify') : result.type === 'wait' ? t('resWait') : result.name ?? (result.target && result.device_id ? device(result.target, result.device_id) : '');
    const why = result.error ? (`res_${result.error}` in automationMessages.hu ? t(`res_${result.error}` as Key) : result.error) : '';
    return why ? `${what}: ${why}` : what;
  }, [t, device]);

  return { t, device, controllerName, error, fieldErrors, time, dateTime, days, stateText, triggerText, actionText, resultText };
}

/** The admin's scenes and automations, refreshed while the page is open (runs show up live). */
function useAutomationsData(api: CentralApi, refreshKey: string) {
  const [data, setData] = useState<AutomationsData>();
  const [failure, setFailure] = useState<unknown>();
  const reload = useCallback(async () => {
    try {
      setData(await api.getAutomations());
      setFailure(undefined);
    } catch (reason) {
      setFailure(reason);
    }
  }, [api]);
  useEffect(() => {
    void reload();
    const timer = window.setInterval(() => { if (!document.hidden) void reload(); }, 5000);
    return () => window.clearInterval(timer);
  }, [reload, refreshKey]);
  return { data, setData, failure, setFailure };
}

interface PanelProps {
  api: CentralApi;
  /** The controllers and devices the user can see, each device with the user's access level. */
  catalog: CatalogController[];
  /** Every user (admins only; a user can notify only themselves). */
  users: AdminUser[];
  isAdmin: boolean;
  refreshKey: string;
  /** The user's AI's proposals waiting for approval (scenes and automations, new, changed or deleted). */
  proposals?: AiApproval[];
}

function useFullScreenDialog() {
  const theme = useTheme();
  return useMediaQuery(theme.breakpoints.down('sm'));
}

// --- device picker and desired state ---------------------------------------------------------------

function DeviceSelect({ catalog, value, onChange, kinds, label, error, needControl }: {
  catalog: CatalogController[]; value: string; onChange: (key: string) => void; kinds: string[] | null; label: string; error?: string;
  /** Only devices the user may control (for actions); otherwise every device they can see (for conditions). */
  needControl?: boolean;
}) {
  const { item } = useAccountText();
  const groups = catalog.map(controller => ({
    controller, devices: controller.devices.filter(device => (!kinds || kinds.includes(device.kind ?? ''))
      && (!needControl || device.access === 'control')),
  })).filter(group => group.devices.length);
  // The chosen device shows with its location: several locations may have a "Lamp".
  const selectedLabel = (key: unknown) => {
    const [target, deviceId] = String(key).split('|');
    const controller = catalog.find(entry => entry.target === target);
    const device = controller?.devices.find(entry => entry.id === deviceId);
    return device ? item(target, controller?.name, device.name) : '';
  };
  return (
    <TextField select label={label} value={value} onChange={event => onChange(event.target.value)} fullWidth
      error={!!error} helperText={error} slotProps={{ select: { renderValue: selectedLabel } }}>
      {groups.map(({ controller, devices }) => [
        <ListSubheader key={`h-${controller.target}`}>{item(controller.target, controller.name)}</ListSubheader>,
        ...devices.map(device => (
          <MenuItem key={deviceKey(controller.target, device.id)} value={deviceKey(controller.target, device.id)}>{device.name}</MenuItem>
        )),
      ])}
    </TextField>
  );
}

function kindOf(catalog: CatalogController[], target: string, deviceId: string) {
  return catalog.find(entry => entry.target === target)?.devices.find(device => device.id === deviceId)?.kind ?? null;
}

type CatalogDevice = CatalogController['devices'][number];

/** The device and feature a setting action names, or undefined (it no longer reports it). */
function featureOf(catalog: CatalogController[], action: SettingAction) {
  const device = catalog.find(entry => entry.target === action.target)?.devices.find(entry => entry.id === action.device_id);
  const verb = action.property === null ? action.action ?? 'press' : undefined;
  const feature = device?.features?.find(item => item.channel === action.channel && item.capability === action.capability
    && item.instance === action.instance && item.property === action.property && item.action === verb);
  return device && feature ? { device, feature } : undefined;
}

type Words = (key: string) => string | undefined;

/** The capability views' own words (a property's or action's name: "Brightness", "Open"), or undefined. */
function useWords(): Words {
  const cap = useMessages(capabilityMessages);
  return useCallback((key: string) => (key in capabilityMessages.hu ? cap(key as never) : undefined), [cap]);
}

/** A feature's name in the UI's language: its driver's label (or the capability's and property's or action's own
 * names), with its channel's name on a multi-channel device. */
function featureName(device: CatalogDevice, feature: SettableFeature, language: string, words: Words) {
  const base = feature.capability.split(':')[0];
  const part = feature.property ? words(`prop.${feature.property}`) ?? feature.property
    : words(`action.${base}.${feature.action}`) ?? words(`action.${feature.action}`) ?? feature.action;
  const generic = ['binary', 'number', 'enum', 'text', 'button'].includes(base);
  const own = feature.label ? driverLabel(device.driver ?? undefined, feature.label, language)
    : generic ? words(`cap.${base}`) ?? base : feature.kind === 'action' ? part ?? base : `${words(`cap.${base}`) ?? base} · ${part}`;
  const channels = new Set((device.features ?? []).map(item => item.channel));
  const channel = feature.channel_name ? driverLabel(device.driver ?? undefined, feature.channel_name, language) : null;
  return channels.size > 1 && channel ? `${channel} · ${own}` : own;
}

/** A value of a feature as the UI says it (on/off, a number with its unit, a choice's own name). */
function valueName(device: CatalogDevice, feature: SettableFeature, value: SettingAction['value'],
  language: string, t: (key: 'stateOn' | 'stateOff' | 'settingSteady') => string) {
  if (feature.kind === 'bool') return value ? t('stateOn') : t('stateOff');
  if (feature.kind === 'number') return `${value}${feature.unit ? ` ${feature.unit}` : ''}`;
  if (feature.kind === 'color' || feature.kind === 'text') return String(value ?? '');
  if (value === null || value === undefined) return t('settingSteady');
  const title = feature.titles?.[String(value)];
  return title ? driverLabel(device.driver ?? undefined, title, language)
    : driverValueLabels(device.driver ?? undefined, language)[String(value)] ?? String(value);
}

/** An action's argument value as the UI says it: a key's or a direction's name, an app's own name, a number, a text. */
function argValueName(device: CatalogDevice, arg: ActionArgument, value: unknown, language: string, t: (key: Key) => string) {
  if (arg.type !== 'enum') return String(value ?? '');
  const title = arg.titles?.[String(value)];
  if (title) return driverLabel(device.driver ?? undefined, title, language);
  const own = driverValueLabels(device.driver ?? undefined, language)[String(value)];
  if (own) return own;
  const word = arg.name === 'direction' ? `dir_${value}` : `key_${value}`;
  if (word in automationMessages.hu) return t(word as Key);
  const text = String(value ?? '');
  return arg.name === 'app' ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

/** An action's arguments in words ("Netflix", "Home", "“news”"). */
function argsText(device: CatalogDevice, feature: SettableFeature, args: SettingAction['args'], language: string,
  t: (key: Key) => string) {
  return (feature.args ?? []).filter(arg => !((arg.name === 'title' || arg.optional) && !args?.[arg.name]))
    .map(arg => arg.type === 'text' ? quoted(String(args?.[arg.name] ?? ''), language) : argValueName(device, arg, args?.[arg.name], language, t)).join(', ');
}

/** An argument's starting value in a new action: the list's first, the lowest number, the doorbell, an empty text. */
function startArg(arg: ActionArgument, action?: string): string | number {
  if (arg.type === 'enum') return arg.values?.[0] ?? '';
  if (arg.type === 'number') return arg.min ?? 0;
  return action === 'play_media' && arg.name === 'url' ? 'chime:doorbell' : '';
}

type ReadingTrigger = Extract<AutomationTrigger, { type: 'reading' }>;
const readingKey = (reading: Pick<WatchableReading, 'channel' | 'capability' | 'instance' | 'property'>) =>
  `${reading.channel}|${reading.capability}|${reading.instance}|${reading.property}`;

/** The device and reading a "reading" condition watches, or undefined (it no longer reports it). */
function readingOf(catalog: CatalogController[], trigger: ReadingTrigger) {
  const device = catalog.find(entry => entry.target === trigger.target)?.devices.find(entry => entry.id === trigger.device_id);
  const reading = device?.readings?.find(item => readingKey(item) === readingKey(trigger));
  return device && reading ? { device, reading } : undefined;
}

/** A reading's name in the UI's language: its driver's label, a sensor's kind ("Motion"), or the capability's and
 * property's names, with its channel's name on a multi-channel device. */
function readingName(device: CatalogDevice, reading: WatchableReading, language: string, words: Words, onOff: string) {
  const [base, sensor] = reading.capability.split(':');
  const part = words(`prop.${reading.property}`) ?? reading.property;
  const own = reading.label ? driverLabel(device.driver ?? undefined, reading.label, language)
    : reading.property === 'on' ? onOff  // a socket's, a light's, a player's on/off: "Socket 2 · On/off state"
    : sensor ? words(`sensor.${sensor}`) ?? sensor
      : ['binary', 'number', 'enum', 'text'].includes(base) ? words(`cap.${base}`) ?? base
        : `${words(`cap.${base}`) ?? base} · ${part}`;
  const channels = new Set((device.readings ?? []).map(item => item.channel));
  const channel = reading.channel_name ? driverLabel(device.driver ?? undefined, reading.channel_name, language) : null;
  const named = channels.size > 1 && channel ? `${channel} · ${own}` : own;
  return reading.unit ? `${named} (${reading.unit})` : named;
}

/** A value of a reading as the UI says it: on/off or yes/no, a choice's own name, a number with its unit. */
function readingValueName(device: CatalogDevice, reading: WatchableReading, value: unknown, language: string,
  t: (key: Key) => string) {
  if (reading.kind === 'bool') return reading.property === 'on' ? t(value ? 'stateOn' : 'stateOff') : t(value ? 'readYes' : 'readNo');
  if (reading.kind === 'number') return `${value}${reading.unit ? ` ${reading.unit}` : ''}`;
  if (reading.kind === 'text') return quoted(String(value), language);
  const title = reading.titles?.[String(value)];
  if (title) return driverLabel(device.driver ?? undefined, title, language);
  const own = driverValueLabels(device.driver ?? undefined, language)[String(value)];
  return own ?? (`rv_${value}` in automationMessages.hu ? t(`rv_${value}` as Key) : String(value));
}

/** A new "reading" condition on a reading: its usual first value (on, above 0, the first choice). */
function readingTrigger(base: { target: string; device_id: string; for_minutes: number; days: number[]; schedule?: WeekSchedule | null },
  reading: WatchableReading): ReadingTrigger {
  const operator = reading.kind === 'number' ? 'gt' : 'eq';
  const value = reading.kind === 'bool' ? true : reading.kind === 'number' ? 0 : reading.kind === 'enum' ? reading.values?.[0] ?? '' : '';
  return { type: 'reading', target: base.target, device_id: base.device_id, channel: reading.channel, capability: reading.capability,
    instance: reading.instance, property: reading.property, operator, value, for_minutes: base.for_minutes, days: base.days,
    schedule: base.schedule ?? null };
}

/** Whether a reading is the same as one of the device's usual values (listed above it): its first channel's on/off, a
 * light's brightness, the plug's power, a weather station's five readings, a room's temperature, a key finder's range. */
function classicReading(kind: string | null, first: number, reading: WatchableReading, shown: TriggerProperty[]) {
  if (reading.channel !== first) return false;
  const [base, sensor] = reading.capability.split(':');
  const same: [TriggerProperty, boolean][] = [
    ['on', reading.property === 'on' && ['switch', 'light', 'media', 'climate', 'swing'].includes(base)],
    ['brightness', base === 'light' && reading.property === 'brightness'],
    ['power_w', base === 'power_meter' && reading.property === 'power'],
    ['room_temperature_c', base === 'climate' && reading.property === 'current_temperature'],
    ['in_range', kind === 'key_finder' && base === 'binary'],
    ['temperature_c', sensor === 'temperature'], ['humidity_percent', sensor === 'humidity'], ['pressure_hpa', sensor === 'pressure'],
    ['wind_speed_kmh', sensor === 'wind_speed'], ['rainfall_mm_per_hour', sensor === 'rainfall'],
  ];
  return same.some(([prop, matches]) => matches && shown.includes(prop));
}

/** A feature's starting value in a new action (what it can be set to first). */
function startValue(feature: SettableFeature): SettingAction['value'] {
  if (feature.kind === 'bool') return true;
  if (feature.kind === 'number') return feature.min ?? 0;
  if (feature.kind === 'enum') return feature.values?.[0] ?? null;
  if (feature.kind === 'color') return '#ffffff';
  if (feature.kind === 'text') return '';
  return undefined;
}

function settingFor(target: string, device: CatalogDevice, feature: SettableFeature): SettingAction {
  const value = startValue(feature);
  return { type: 'setting', target, device_id: device.id, channel: feature.channel, capability: feature.capability,
    instance: feature.instance, property: feature.property, ...(value !== undefined ? { value } : {}),
    ...(feature.action ? { action: feature.action } : {}),
    ...(feature.kind === 'action' ? { args: Object.fromEntries((feature.args ?? []).map(arg => [arg.name, startArg(arg, feature.action)])) } : {}) };
}

/** The first device's first settable feature (a new "setting" action), or undefined when no device has one. */
function firstSetting(catalog: CatalogController[]): SettingAction | undefined {
  for (const controller of catalog) {
    const device = controller.devices.find(entry => entry.features?.length);
    if (device) return settingFor(controller.target, device, device.features![0]);
  }
  return undefined;
}

const featureKey = (feature: Pick<SettableFeature, 'channel' | 'capability' | 'instance' | 'property' | 'action'>) =>
  `${feature.channel}|${feature.capability}|${feature.instance}|${feature.property ?? ''}|${feature.action ?? ''}`;

/** A setting action: the device, which of its features, and the value (a button: pressed). */
function SettingRow({ catalog, action, onChange }: {
  catalog: CatalogController[]; action: SettingAction; onChange: (action: AutomationAction) => void;
}) {
  const t = useMessages(automationMessages);
  const { language } = useI18n();
  const words = useWords();
  const { item } = useAccountText();
  const devices = catalog.flatMap(controller => controller.devices.filter(device => device.features?.length)
    .map(device => ({ target: controller.target, controller: controller.name, device })));
  const found = featureOf(catalog, action);
  const feature = found?.feature;
  return (
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} alignItems={{ sm: 'flex-start' }} data-testid="setting-action">
      <TextField select label={t('settingDevice')} value={deviceKey(action.target, action.device_id)} sx={{ flex: 2, minWidth: 0 }}
        onChange={event => {
          const next = devices.find(entry => deviceKey(entry.target, entry.device.id) === event.target.value);
          if (next) onChange(settingFor(next.target, next.device, next.device.features![0]));
        }}>
        {devices.map(entry => (
          <MenuItem key={deviceKey(entry.target, entry.device.id)} value={deviceKey(entry.target, entry.device.id)}>
            {item(entry.target, entry.controller, entry.device.name)}
          </MenuItem>
        ))}
      </TextField>
      <TextField select label={t('settingFeature')} value={feature ? featureKey(feature) : ''} sx={{ flex: 2, minWidth: 0 }}
        onChange={event => {
          const next = found?.device.features?.find(entry => featureKey(entry) === event.target.value);
          if (found && next) onChange(settingFor(action.target, found.device, next));
        }}>
        {(found?.device.features ?? []).map(entry => (
          <MenuItem key={featureKey(entry)} value={featureKey(entry)}>{featureName(found!.device, entry, language, words)}</MenuItem>
        ))}
      </TextField>
      <Box sx={{ flex: 2, minWidth: 0 }}>
        {feature?.kind === 'press' && <Typography color="text.secondary" sx={{ pt: 2 }}>{t('settingPress')}</Typography>}
        {feature?.kind === 'action' && found && (
          <Stack spacing={1.5}>
            {(feature.args ?? []).map(arg => {
              const value = action.args?.[arg.name] ?? '';
              const set = (next: string | number) => onChange({ ...action, args: { ...action.args, [arg.name]: next } });
              const label = t((arg.name === 'key' && arg.type === 'text' ? 'arg_keyName'
                : feature.action === 'open' && arg.name === 'app' ? 'arg_open' : `arg_${arg.name}`) as Key);
              if (arg.type === 'enum') {
                return (
                  <TextField key={arg.name} select label={label} value={String(value)} fullWidth data-testid={`setting-arg-${arg.name}`}
                    onChange={event => set(event.target.value)}>
                    {(arg.values ?? []).map(entry => (
                      <MenuItem key={entry} value={entry}>{argValueName(found.device, arg, entry, language, t)}</MenuItem>
                    ))}
                  </TextField>
                );
              }
              if (arg.type === 'number') {
                return (
                  <TextField key={arg.name} type="number" label={label} value={value} fullWidth data-testid={`setting-arg-${arg.name}`}
                    slotProps={{ htmlInput: { min: arg.min, max: arg.max, step: arg.step ?? 'any' } }}
                    onChange={event => set(event.target.value === '' ? arg.min ?? 0 : Number(event.target.value))} />
                );
              }
              return (
                <TextField key={arg.name} label={label} value={String(value)} fullWidth data-testid={`setting-arg-${arg.name}`}
                  slotProps={{ htmlInput: { maxLength: 200 } }} onChange={event => set(event.target.value)} />
              );
            })}
          </Stack>
        )}
        {feature?.kind === 'bool' && (
          <ToggleButtonGroup exclusive color="primary" value={action.value ? 'on' : 'off'} sx={{ height: 56 }}
            onChange={(_, next: 'on' | 'off' | null) => next && onChange({ ...action, value: next === 'on' })}>
            <ToggleButton value="on" sx={{ px: 2 }}>{t('stateOn')}</ToggleButton>
            <ToggleButton value="off" sx={{ px: 2 }}>{t('stateOff')}</ToggleButton>
          </ToggleButtonGroup>
        )}
        {feature?.kind === 'number' && (
          <TextField type="number" label={t('settingValue')} value={action.value ?? ''} fullWidth
            helperText={`${feature.min}–${feature.max}${feature.unit ? ` ${feature.unit}` : ''}`}
            slotProps={{ htmlInput: { min: feature.min, max: feature.max, step: feature.step ?? 'any' } }}
            onChange={event => onChange({ ...action, value: event.target.value === '' ? feature.min ?? 0 : Number(event.target.value) })} />
        )}
        {feature?.kind === 'enum' && found && (
          <TextField select label={t('settingValue')} value={action.value ?? ''} fullWidth
            onChange={event => onChange({ ...action, value: event.target.value === '' ? null : event.target.value })}>
            {feature.steady && <MenuItem value="">{t('settingSteady')}</MenuItem>}
            {(feature.values ?? []).map(value => (
              <MenuItem key={value} value={value}>{valueName(found.device, feature, value, language, t)}</MenuItem>
            ))}
          </TextField>
        )}
        {feature?.kind === 'color' && (
          <TextField type="color" label={t('settingValue')} value={typeof action.value === 'string' ? action.value : '#ffffff'} fullWidth
            onChange={event => onChange({ ...action, value: event.target.value.toLowerCase() })} />
        )}
        {feature?.kind === 'text' && (
          <TextField label={t('settingValue')} value={typeof action.value === 'string' ? action.value : ''} fullWidth
            slotProps={{ htmlInput: { maxLength: 200 } }} onChange={event => onChange({ ...action, value: event.target.value })} />
        )}
      </Box>
    </Stack>
  );
}

/** Whether a device has a brightness: a lamp, or a switch-kind device that is a light (a dimmer, a bulb). */
function dimmableOf(catalog: CatalogController[], target: string, deviceId: string) {
  const device = catalog.find(entry => entry.target === target)?.devices.find(item => item.id === deviceId);
  return device?.kind === 'lamp' || (device?.kind === 'switch' && !!device.dimmable);
}

/** A media player that is to play: one of the controller's sounds or a web address, and the volume. */
function PlayFields({ action, onChange }: { action: DeviceAction; onChange: (action: DeviceAction) => void }) {
  const t = useMessages(automationMessages);
  const play = action.state.play ?? { url: 'chime:doorbell' };
  const sound = play.url.startsWith('chime:') ? play.url.slice(6) : play.url.startsWith('say:') ? 'say' : 'url';
  const set = (state: Partial<DesiredState>) => onChange({ ...action, state: { ...action.state, on: true, ...state } });
  return (
    <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.5} sx={{ flex: 3, minWidth: 0 }}>
      <TextField select label={t('playWhat')} value={sound} sx={{ minWidth: 170 }}
        onChange={event => set({ play: event.target.value === 'url' ? { url: '', title: '' }
          : event.target.value === 'say' ? { url: 'say:', title: '' } : { url: `chime:${event.target.value}` } })}>
        {SOUNDS.map(name => <MenuItem key={name} value={name}>{t(`sound_${name}` as Key)}</MenuItem>)}
        <MenuItem value="say">{t('playSay')}</MenuItem>
        <MenuItem value="url">{t('playAddress')}</MenuItem>
      </TextField>
      {sound === 'say' && (
        <TextField label={t('playSayText')} value={play.url.slice(4)} sx={{ flex: 3, minWidth: 200 }}
          slotProps={{ htmlInput: { maxLength: 190 } }}
          onChange={event => set({ play: { url: `say:${event.target.value.replace(/[\u0000-\u001f]/g, ' ')}`, title: '' } })} />
      )}
      {sound === 'url' && (
        <>
          <TextField label={t('playUrl')} value={play.url} placeholder="https://" sx={{ flex: 2, minWidth: 180 }}
            onChange={event => set({ play: { ...play, url: event.target.value } })} />
          <TextField label={t('playTitle')} value={play.title ?? ''} sx={{ flex: 1, minWidth: 120 }}
            onChange={event => set({ play: { ...play, title: event.target.value } })} />
        </>
      )}
      <TextField type="number" label={t('playVolume')} placeholder={t('playVolumeHint')} value={action.state.volume ?? ''}
        sx={{ width: 130 }} slotProps={{ htmlInput: { min: 0, max: 100 }, inputLabel: { shrink: true } }}
        onChange={event => {
          const value = event.target.value === '' ? undefined : Math.max(0, Math.min(100, Math.round(Number(event.target.value))));
          const { volume: _, ...rest } = action.state;
          onChange({ ...action, state: value === undefined ? rest : { ...rest, volume: value } });
        }} />
    </Stack>
  );
}

/** An air conditioner that is on: its mode, fan, louvres, preset and switches (round icons, from the unit's own
 * lists; nothing chosen: unchanged) and an optional target temperature. */
function ClimateFields({ catalog, action, onChange }: {
  catalog: CatalogController[]; action: DeviceAction; onChange: (action: DeviceAction) => void;
}) {
  const t = useMessages(automationMessages);
  const { target_temperature: target, ...rest } = action.state;
  const choices = catalog.find(entry => entry.target === action.target)?.devices.find(device => device.id === action.device_id)?.climate ?? {};
  const { on: _on, ...settings } = rest;
  return (
    <Stack gap={1} sx={{ pl: { sm: 1.5 }, borderLeft: { sm: 2 }, borderColor: { sm: 'divider' } }}>
      <TextField type="number" label={t('climateTarget')} placeholder={t('climate_keep')} value={target ?? ''} sx={{ width: 170 }}
        size="small" slotProps={{ htmlInput: { min: 16, max: 30 }, inputLabel: { shrink: true } }}
        onChange={event => {
          const value = event.target.value === '' ? undefined : Math.max(16, Math.min(30, Math.round(Number(event.target.value))));
          onChange({ ...action, state: { ...rest, on: true, ...(value !== undefined ? { target_temperature: value } : {}) } });
        }} />
      <ClimatePicker choices={choices} value={settings}
        onChange={next => onChange({ ...action, state: { ...(next as Partial<DesiredState>), on: true,
          ...(target !== undefined ? { target_temperature: target } : {}) } })} />
    </Stack>
  );
}

/** One device with its desired state: on/off and, for a lamp, an optional brightness. */
function DeviceStateRow({ catalog, action, onChange, onRemove, error }: {
  catalog: CatalogController[]; action: DeviceAction; onChange: (action: DeviceAction) => void; onRemove?: () => void; error?: string;
}) {
  const t = useMessages(automationMessages);
  const kind = kindOf(catalog, action.target, action.device_id);
  return (
    <Stack gap={1}>
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} alignItems={{ sm: 'flex-start' }}>
      <Box sx={{ flex: 2, minWidth: 0 }}>
        <DeviceSelect catalog={catalog} kinds={CONTROLLABLE} label={t('device')} error={error} needControl
          value={action.device_id ? deviceKey(action.target, action.device_id) : ''}
          onChange={key => {
            const [target, deviceId] = key.split('|');
            const player = kindOf(catalog, target, deviceId) === 'media_player';
            onChange({ type: 'device', target, device_id: deviceId, state: { on: action.state.on,
              ...(player && action.state.on ? { play: { url: 'chime:doorbell' } } : {}) } });
          }} />
      </Box>
      <Stack direction="row" spacing={1.5} alignItems="center" sx={{ flex: 2 }}>
        <ToggleButtonGroup exclusive color="primary" value={action.state.on ? 'on' : 'off'} sx={{ height: 56 }}
          onChange={(_, next: 'on' | 'off' | null) => next && onChange({ ...action, state: next === 'on'
            ? { ...action.state, on: true, ...(kind === 'media_player' && !action.state.play ? { play: { url: 'chime:doorbell' } } : {}) }
            : { on: false } })}>
          <ToggleButton value="on" sx={{ px: 2 }}>{kind === 'baby_swing' ? t('swingRunning') : kind === 'key_finder' ? t('beepOn') : t('stateOn')}</ToggleButton>
          <ToggleButton value="off" sx={{ px: 2 }}>{kind === 'key_finder' ? t('beepOff') : t('stateOff')}</ToggleButton>
        </ToggleButtonGroup>
        {kind === 'media_player' && action.state.on && <PlayFields action={action} onChange={onChange} />}
        {dimmableOf(catalog, action.target, action.device_id) && action.state.on && (
          <TextField type="number" label={t('brightness')} placeholder={t('brightnessHint')}
            value={action.state.brightness ?? ''} sx={{ width: 150 }}
            slotProps={{ htmlInput: { min: 1, max: 100 }, inputLabel: { shrink: true } }}
            onChange={event => {
              const value = event.target.value === '' ? undefined : Math.max(1, Math.min(100, Math.round(Number(event.target.value))));
              onChange({ ...action, state: { on: true, ...(value ? { brightness: value } : {}) } });
            }} />
        )}
        <Box sx={{ flex: 1 }} />
        {onRemove && (
          <Tooltip title={t('removeRow')}>
            <IconButton aria-label={t('removeRow')} onClick={onRemove}><DeleteOutline /></IconButton>
          </Tooltip>
        )}
      </Stack>
    </Stack>
    {kind === 'climate' && action.state.on && <ClimateFields catalog={catalog} action={action} onChange={onChange} />}
    {kind === 'baby_swing' && action.state.on && (
      <Box sx={{ pl: { sm: 1.5 }, borderLeft: { sm: 2 }, borderColor: { sm: 'divider' } }}>
        <SwingPicker value={(({ on: _on, ...settings }) => settings)(action.state)}
          choices={catalog.find(entry => entry.target === action.target)?.devices.find(device => device.id === action.device_id)?.swing ?? {}}
          onChange={next => onChange({ ...action, state: { ...(next as Partial<DesiredState>), on: true } })} />
      </Box>
    )}
    </Stack>
  );
}

function DayPicker({ value, onChange, error }: { value: number[]; onChange: (days: number[]) => void; error?: string }) {
  const t = useMessages(automationMessages);
  return (
    <Box>
      <Typography variant="body2" color="text.secondary" mb={0.5}>{t('days')}</Typography>
      <ToggleButtonGroup size="small" color="primary" value={value} onChange={(_, next: number[]) => onChange(next)} aria-label={t('days')}
        sx={{ flexWrap: 'wrap' }}>
        {ALL_DAYS.map(day => (
          <ToggleButton key={day} value={day} aria-label={t(`dayLong${day}` as Key)} sx={{ minWidth: 44 }}>{t(`day${day}` as Key)}</ToggleButton>
        ))}
      </ToggleButtonGroup>
      {error && <Typography variant="caption" color="error" display="block" mt={0.5}>{error}</Typography>}
    </Box>
  );
}

function DeleteDialog({ title, onCancel, onConfirm }: { title?: string; onCancel: () => void; onConfirm: () => void }) {
  const t = useMessages(automationMessages);
  return (
    <Dialog open={!!title} onClose={onCancel} maxWidth="xs" fullWidth>
      <DialogTitle>{title}</DialogTitle>
      <DialogContent><DialogContentText>{t('deleteHint')}</DialogContentText></DialogContent>
      <DialogActions>
        <Button onClick={onCancel}>{t('cancel')}</Button>
        <Button color="error" variant="contained" onClick={onConfirm}>{t('delete')}</Button>
      </DialogActions>
    </Dialog>
  );
}

function RunChip({ ok, at, text }: { ok: boolean | null; at: number | null; text: ReturnType<typeof useAutomationText> }) {
  if (!at) return <Chip size="small" variant="outlined" label={text.t('neverRan')} />;
  return (
    <Chip size="small" variant="outlined" color={ok ? 'success' : 'error'}
      icon={ok ? <CheckCircleOutline /> : <ErrorOutline />}
      label={text.t(ok ? 'lastRun' : 'lastRunFailed', { time: text.dateTime(at) })} />
  );
}

/** Whose it is (when not the viewer's own) and whether it is shared with everyone. */
function OwnerChips({ mine, ownerName, shared, aiSource }: { mine: boolean; ownerName: string; shared?: boolean; aiSource?: string | null }) {
  const t = useMessages(automationMessages);
  const at = useMessages(aiMessages);
  if (mine && !shared && !aiSource) return null;
  return (
    <Stack direction="row" spacing={0.75} my={0.5} flexWrap="wrap" useFlexGap>
      {!mine && <Chip size="small" variant="outlined" label={t('ownerChip', { name: ownerName })} />}
      {shared && <Chip size="small" variant="outlined" color="primary" label={t('sharedChip')} />}
      {aiSource && <Chip size="small" variant="outlined" color="secondary" icon={<AutoAwesomeOutlined />} label={at('aiSource', { name: aiSource })} />}
    </Stack>
  );
}

// --- scenes ----------------------------------------------------------------------------------------

const emptyDeviceAction = (): DeviceAction => ({ type: 'device', target: '', device_id: '', state: { on: true } });
const emptyTagAction = (catalog: CatalogController[]): TagAction => ({ type: 'tag', tag: tagsOf(catalog)[0] ?? '', state: { on: true } });

/** Every tag of the devices in the catalogue, each once whatever its case. */
function tagsOf(catalog: CatalogController[]) {
  const found = new Map<string, string>();
  for (const controller of catalog) for (const device of controller.devices) for (const tag of device.tags ?? []) {
    if (!found.has(tag.toLocaleLowerCase())) found.set(tag.toLocaleLowerCase(), tag);
  }
  return [...found.values()].sort((a, b) => a.localeCompare(b));
}

/** A tag with its desired state: every device (channel) carrying it, on or off. */
function TagStateRow({ catalog, action, onChange, onRemove, error }: {
  catalog: CatalogController[]; action: TagAction; onChange: (action: TagAction) => void; onRemove?: () => void; error?: string;
}) {
  const t = useMessages(automationMessages);
  return (
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} alignItems={{ sm: 'flex-start' }}>
      <Autocomplete freeSolo options={tagsOf(catalog)} value={action.tag} sx={{ flex: 2, minWidth: 0 }}
        onInputChange={(_, value) => onChange({ ...action, tag: value })}
        renderInput={params => <TextField {...params} label={t('tag')} error={!!error} helperText={error ?? t('tagHint')}
          inputProps={{ ...params.inputProps, maxLength: 40 }} />} />
      <Stack direction="row" spacing={1.5} alignItems="center" sx={{ flex: 2 }}>
        <ToggleButtonGroup exclusive color="primary" value={action.state.on ? 'on' : 'off'} sx={{ height: 56 }}
          onChange={(_, next: 'on' | 'off' | null) => next && onChange({ ...action, state: { on: next === 'on' } })}>
          <ToggleButton value="on" sx={{ px: 2 }}>{t('stateOn')}</ToggleButton>
          <ToggleButton value="off" sx={{ px: 2 }}>{t('stateOff')}</ToggleButton>
        </ToggleButtonGroup>
        <Box sx={{ flex: 1 }} />
        {onRemove && (
          <Tooltip title={t('removeRow')}>
            <IconButton aria-label={t('removeRow')} onClick={onRemove}><DeleteOutline /></IconButton>
          </Tooltip>
        )}
      </Stack>
    </Stack>
  );
}

function SceneEditor({ api, catalog, scene, isAdmin, onClose, onSaved, submit }: {
  api: CentralApi; catalog: CatalogController[]; scene: Scene | 'new'; isAdmin: boolean; onClose: () => void; onSaved: (data: AutomationsData) => void;
  /** Saving an AI's proposal as edited (instead of saving the scene directly). */
  submit?: (input: SceneInput) => Promise<AutomationsData>;
}) {
  const t = useMessages(automationMessages);
  const text = useAutomationText(catalog, [], []);
  const fullScreen = useFullScreenDialog();
  const [name, setName] = useState(scene === 'new' ? '' : scene.name);
  const [actions, setActions] = useState<SceneAction[]>(scene === 'new' ? [emptyDeviceAction()] : scene.actions);
  const [shared, setShared] = useState(scene === 'new' ? isAdmin : scene.shared);
  const [failure, setFailure] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const errors = text.fieldErrors(failure);

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const input: SceneInput = { ...(scene === 'new' ? {} : { id: scene.id }), name, actions, shared };
      onSaved(await (submit ? submit(input) : api.saveScene(input)));
    } catch (reason) {
      setFailure(reason);
    } finally {
      setBusy(false);
    }
  }

  const general = failure && !Object.keys(errors).length ? text.error(failure) : errors.actions;
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="md" fullScreen={fullScreen} PaperProps={{ component: 'form', onSubmit: save }}>
      <DialogTitle>{scene === 'new' ? t('newScene') : t('editScene')}</DialogTitle>
      <DialogContent>
        <Stack spacing={2.5} pt={1}>
          {general && <Alert severity="error">{general}</Alert>}
          <TextField label={t('sceneName')} placeholder={t('sceneNamePlaceholder')} value={name} autoFocus
            onChange={event => setName(event.target.value)} error={!!errors.name} helperText={errors.name}
            slotProps={{ htmlInput: { maxLength: 80 } }} sx={{ maxWidth: 420 }} />
          {isAdmin && (
            <FormControlLabel control={<Switch checked={shared} onChange={event => setShared(event.target.checked)} />}
              label={<Box><Typography>{t('sharedLabel')}</Typography>
                <Typography variant="body2" color="text.secondary">{t('sharedHint')}</Typography></Box>} />
          )}
          <Typography fontWeight={650}>{t('sceneDevices')}</Typography>
          {actions.map((action, index) => (
            <Fragment key={index}>
              {index > 0 && <Divider sx={{ display: { sm: 'none' } }} />}
              {action.type === 'setting' ? (
                // A setting or a button in the scene (a LED, an effect, a TV's app): AUT-H4.
                <Stack direction="row" spacing={1} alignItems="flex-start">
                  <Box sx={{ flex: 1, minWidth: 0 }}>
                    <SettingRow catalog={catalog} action={action}
                      onChange={next => setActions(current => current.map((item, i) => (i === index ? next as SceneAction : item)))} />
                    {errors[`actions.${index}`] && <Typography variant="caption" color="error">{errors[`actions.${index}`]}</Typography>}
                  </Box>
                  {actions.length > 1 && (
                    <Tooltip title={t('removeRow')}>
                      <IconButton aria-label={t('removeRow')} sx={{ mt: 1 }}
                        onClick={() => setActions(current => current.filter((_, i) => i !== index))}><DeleteOutline /></IconButton>
                    </Tooltip>
                  )}
                </Stack>
              ) : action.type === 'tag' ? (
                <TagStateRow catalog={catalog} action={action} error={errors[`actions.${index}`]}
                  onChange={next => setActions(current => current.map((item, i) => (i === index ? next : item)))}
                  onRemove={actions.length > 1 ? () => setActions(current => current.filter((_, i) => i !== index)) : undefined} />
              ) : (
                <DeviceStateRow catalog={catalog} action={action} error={errors[`actions.${index}`]}
                  onChange={next => setActions(current => current.map((item, i) => (i === index ? next : item)))}
                  onRemove={actions.length > 1 ? () => setActions(current => current.filter((_, i) => i !== index)) : undefined} />
              )}
            </Fragment>
          ))}
          <Box>
            <Button startIcon={<Add />} onClick={() => setActions(current => [...current, emptyDeviceAction()])}
              disabled={actions.length >= 30}>{t('addDevice')}</Button>
            <Button startIcon={<Add />} onClick={() => setActions(current => [...current, emptyTagAction(catalog)])}
              disabled={actions.length >= 30}>{t('addTag')}</Button>
            <Button startIcon={<Add />} onClick={() => { const first = firstSetting(catalog); if (first) setActions(current => [...current, first]); }}
              disabled={actions.length >= 30 || !firstSetting(catalog)}>{t('addSetting')}</Button>
          </Box>
          {actions.some(action => action.type === 'device' && kindOf(catalog, action.target, action.device_id) === 'tv') && (
            <Typography variant="body2" color="text.secondary">{t('tvPowerNote')}</Typography>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{t('cancel')}</Button>
        <Button type="submit" variant="contained" disabled={busy || !name.trim()}>{t('save')}</Button>
      </DialogActions>
    </Dialog>
  );
}

/** Admin tab: scenes with their devices; create, edit, run and delete. */
type AutomationText = ReturnType<typeof useAutomationText>;

/** The AI's proposals for this page (scenes or automations): what it would be (and what it is now, for a change or a
 * deletion), saved as proposed, opened in the editor to change it first, or discarded. */
function ProposalCards({ kind, proposals, data, text, api, onEdit, onDone }: {
  kind: 'scene' | 'automation'; proposals: AiApproval[]; data: AutomationsData; text: AutomationText; api: CentralApi;
  onEdit: (proposal: AiApproval) => void; onDone: (data: AutomationsData, notice: string) => void;
}) {
  const at = useMessages(aiMessages);
  const [busy, setBusy] = useState('');
  const [failure, setFailure] = useState<unknown>();
  const mine = proposals.filter(item => item.kind.startsWith(kind));
  if (!mine.length || !api.decideAiApproval) return null;

  const lines = (item: { trigger?: AutomationTrigger; actions: AutomationAction[] }) => (
    <>
      {item.trigger && <Typography variant="body2">{text.triggerText(item.trigger)}</Typography>}
      <Typography variant="body2" color="text.secondary">→ {item.actions.map(text.actionText).join(' · ')}</Typography>
    </>
  );
  const decide = async (proposal: AiApproval, approve: boolean) => {
    setBusy(proposal.id);
    try {
      const done = await api.decideAiApproval!(proposal.id, approve);
      if (approve && done.status !== 'executed') throw new Error(JSON.stringify((done as { result?: unknown }).result ?? ''));
      onDone(await api.getAutomations(), at(!approve ? 'proposalDiscarded' : proposal.summary.change === 'delete' ? 'proposalDeleted' : 'proposalSaved'));
    } catch (reason) {
      setFailure(reason);
    } finally {
      setBusy('');
    }
  };

  return (
    <Stack spacing={1.5} data-testid="ai-proposals">
      <Typography variant="subtitle1" fontWeight={650}>{at('proposalsTitle')}</Typography>
      {failure !== undefined && <Alert severity="error" onClose={() => setFailure(undefined)}>{text.error(failure)}</Alert>}
      {mine.map(proposal => {
        const summary = proposal.summary;
        const current = summary.id ? (kind === 'scene' ? data.scenes : data.automations).find(item => item.id === summary.id) : undefined;
        const draft = summary.draft;
        return (
          <Card key={proposal.id} component="article" aria-label={approvalText(proposal, at)} data-testid="ai-proposal"
            sx={{ p: { xs: 2, sm: 2.5 }, borderLeft: 4, borderColor: 'secondary.main' }}>
            <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
              <AutoAwesomeOutlined color="secondary" fontSize="small" />
              <Typography fontWeight={650} sx={{ flex: 1, minWidth: 0 }}>{approvalText(proposal, at)}</Typography>
              <Typography variant="caption" color="text.secondary">{at('proposalFrom', { token: proposal.token_name ?? 'AI' })}</Typography>
            </Stack>
            {current && summary.change !== 'new' && (
              <Box mt={1}>
                <Typography variant="caption" color="text.secondary">{at('proposalNow')}</Typography>
                {lines(current)}
              </Box>
            )}
            {draft && (
              <Box mt={1}>
                {summary.change === 'edit' && <Typography variant="caption" color="text.secondary">{at('proposalWillBe')}</Typography>}
                {lines(draft)}
              </Box>
            )}
            <Stack direction="row" spacing={1} mt={1.5} justifyContent="flex-end" flexWrap="wrap" useFlexGap>
              <Button color="error" disabled={busy === proposal.id} onClick={() => void decide(proposal, false)}>{at('proposalDiscard')}</Button>
              {summary.change !== 'delete' && (
                <Button startIcon={<EditOutlined />} disabled={busy === proposal.id} onClick={() => onEdit(proposal)}>{at('proposalEdit')}</Button>
              )}
              <Button variant="contained" color={summary.change === 'delete' ? 'error' : 'primary'} disabled={busy === proposal.id}
                startIcon={busy === proposal.id ? <CircularProgress size={16} /> : undefined}
                onClick={() => void decide(proposal, true)}>{at(summary.change === 'delete' ? 'proposalDelete' : 'proposalSave')}</Button>
            </Stack>
          </Card>
        );
      })}
    </Stack>
  );
}

export function ScenesPanel({ api, catalog, users, isAdmin, refreshKey, proposals = [] }: PanelProps) {
  const { data, setData, failure, setFailure } = useAutomationsData(api, refreshKey);
  const text = useAutomationText(catalog, users, data?.scenes ?? []);
  const { t } = text;
  const [editing, setEditing] = useState<Scene | 'new'>();
  const [proposal, setProposal] = useState<AiApproval>();
  const [toDelete, setToDelete] = useState<Scene>();
  const [notice, setNotice] = useState('');
  const [running, setRunning] = useState('');

  if (!data) return failure ? <Alert severity="error">{text.error(failure)}</Alert> : <Box sx={{ display: 'grid', placeItems: 'center', py: 6 }}><CircularProgress /></Box>;

  async function run(scene: Scene) {
    setRunning(scene.id);
    try {
      const result = await api.runScene(scene.id);
      const failed = result.results.filter(item => !item.ok).map(text.resultText);
      setNotice(failed.length ? t('scenePartly', { name: scene.name, failed: failed.join(', ') }) : t('sceneDone', { name: scene.name }));
      setData(await api.getAutomations());
    } catch (reason) {
      setFailure(reason);
    } finally {
      setRunning('');
    }
  }

  return (
    <Stack spacing={2}>
      <Stack direction="row" alignItems="flex-start" spacing={2} flexWrap="wrap" useFlexGap>
        <Box sx={{ flex: 1, minWidth: 240 }}>
          <Typography variant="h6" component="h2">{t('scenesTitle')}</Typography>
          <Typography variant="body2" color="text.secondary">{t(isAdmin ? 'scenesIntroAdmin' : 'scenesIntro')}</Typography>
        </Box>
        <Button variant="contained" startIcon={<Add />} onClick={() => setEditing('new')}>{t('newScene')}</Button>
      </Stack>
      {failure !== undefined && <Alert severity="error" onClose={() => setFailure(undefined)}>{text.error(failure)}</Alert>}
      <ProposalCards kind="scene" proposals={proposals} data={data} text={text} api={api}
        onDone={(next, done) => { setData(next); setNotice(done); }}
        onEdit={item => {
          const current = data.scenes.find(scene => scene.id === item.summary.id);
          setProposal(item);
          setEditing({ ...(current ?? { id: '', owner_id: '', owner_name: '', shared: false, mine: true, runnable: true, created_at: 0, updated_at: 0 }),
            name: item.summary.draft?.name ?? '', actions: (item.summary.draft?.actions ?? []) as SceneAction[] });
        }} />
      {data.scenes.length === 0 && <Card sx={{ p: 3 }}><Typography color="text.secondary">{t('noScenes')}</Typography></Card>}
      {data.scenes.map(scene => (
        <Card key={scene.id} component="section" aria-label={scene.name} sx={{ p: { xs: 2, sm: 2.5 } }}>
          <Stack direction="row" alignItems="center" spacing={1} flexWrap="wrap" useFlexGap>
            <Typography variant="h6" component="h3" sx={{ flex: 1, minWidth: 0 }} noWrap>{scene.name}</Typography>
            {scene.runnable && (
              <Button variant="outlined" size="small" startIcon={running === scene.id ? <CircularProgress size={16} /> : <PlayArrow />}
                disabled={!!running} onClick={() => void run(scene)}>{t('run')}</Button>
            )}
            {(scene.mine || isAdmin) && (
              <>
                <Tooltip title={t('edit')}><IconButton aria-label={`${t('edit')}: ${scene.name}`} onClick={() => setEditing(scene)}><EditOutlined /></IconButton></Tooltip>
                <Tooltip title={t('delete')}><IconButton aria-label={`${t('delete')}: ${scene.name}`} onClick={() => setToDelete(scene)}><DeleteOutline /></IconButton></Tooltip>
              </>
            )}
          </Stack>
          <OwnerChips mine={scene.mine} ownerName={scene.owner_name} shared={scene.shared} aiSource={scene.ai_source} />
          <Stack direction="row" spacing={1} mt={1} flexWrap="wrap" useFlexGap>
            {scene.actions.map((action, index) => (
              <Chip key={index} size="small"
                label={text.actionText(action)} />
            ))}
          </Stack>
        </Card>
      ))}
      <RunsList runs={data.runs.filter(item => item.source === 'scene')} text={text} />
      {editing && (
        <SceneEditor api={api} catalog={catalog} scene={editing} isAdmin={isAdmin}
          onClose={() => { setEditing(undefined); setProposal(undefined); }}
          submit={proposal && api.decideAiApproval ? async input => {
            const done = await api.decideAiApproval!(proposal.id, true, { ...input, id: undefined });
            if (done.status !== 'executed') throw new Error(JSON.stringify((done as { result?: unknown }).result ?? ''));
            return api.getAutomations();
          } : undefined}
          onSaved={next => { setData(next); setEditing(undefined); setProposal(undefined); setNotice(t('sceneSaved')); }} />
      )}
      <DeleteDialog title={toDelete && t('deleteSceneTitle', { name: toDelete.name })} onCancel={() => setToDelete(undefined)}
        onConfirm={() => {
          const scene = toDelete!;
          setToDelete(undefined);
          api.deleteScene(scene.id).then(next => { setData(next); setNotice(t('sceneDeleted')); }, setFailure);
        }} />
      <Snackbar open={!!notice} autoHideDuration={5000} onClose={() => setNotice('')} message={notice}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }} />
    </Stack>
  );
}

// --- automations -----------------------------------------------------------------------------------

type Template = 'time' | 'sun' | 'alert' | 'offline' | 'health';

function template(kind: Template, catalog: CatalogController[], isAdmin: boolean): AutomationInput {
  const weather = catalog.flatMap(controller => controller.devices.filter(device => device.kind === 'weather_station')
    .map(device => ({ target: controller.target, device_id: device.id })))[0];
  // Without a weather station: the first device that can be on or off (its "on" state).
  const switchable = catalog.flatMap(controller => controller.devices.filter(device => device.kind !== 'weather_station')
    .map(device => ({ target: controller.target, device_id: device.id })))[0];
  const source = weather ?? switchable;
  const firstController = catalog[0];
  const notify: AutomationAction = { type: 'notify', recipients: isAdmin ? 'admins' : 'self', message: '' };
  switch (kind) {
    case 'time': return { name: '', enabled: true, trigger: { type: 'time', at: '22:00', days: ALL_DAYS }, actions: [emptyDeviceAction()] };
    case 'sun': return { name: '', enabled: true, trigger: { type: 'sun', event: 'sunset', offset_minutes: 0, days: ALL_DAYS }, actions: [emptyDeviceAction()] };
    case 'alert': return { name: '', enabled: true, trigger: { type: 'device', target: source?.target ?? '', device_id: source?.device_id ?? '',
      property: weather ? 'temperature_c' : 'on', operator: weather ? 'gt' : 'eq', value: weather ? 30 : true, for_minutes: 5, days: ALL_DAYS }, actions: [notify] };
    case 'offline': return { name: '', enabled: true, trigger: { type: 'controller', target: firstController?.target ?? '', for_minutes: 5, days: ALL_DAYS }, actions: [notify] };
    case 'health': return { name: '', enabled: true, trigger: { type: 'system', target: machines(catalog)[0]?.target ?? '', property: 'cpu_temp_c',
      operator: 'gt', value: SYSTEM_PROPERTIES.cpu_temp_c.value, for_minutes: 10, days: ALL_DAYS }, actions: [notify] };
  }
}

/** The value a "reading" condition waits for: yes/no, above or below a number, a choice or a text (is / is not). */
function ReadingValue({ trigger, reading, device, errors, onChange }: {
  trigger: ReadingTrigger; reading: WatchableReading | undefined; device: CatalogDevice | undefined;
  errors: Record<string, string>; onChange: (trigger: AutomationTrigger) => void;
}) {
  const t = useMessages(automationMessages);
  const { language } = useI18n();
  if (!reading || !device) return null;
  const name = (value: unknown) => readingValueName(device, reading, value, language, t);
  if (reading.kind === 'bool') {
    return (
      <TextField select label={t('boolValue')} value={trigger.value ? 'true' : 'false'} sx={{ minWidth: 200 }} data-testid="reading-value"
        onChange={event => onChange({ ...trigger, operator: 'eq', value: event.target.value === 'true' })}>
        {/* An on/off as the device's usual one says it ("Bekapcsol"), a sensor's as yes/no. */}
        <MenuItem value="true">{reading.property === 'on' ? t('boolOn') : name(true)}</MenuItem>
        <MenuItem value="false">{reading.property === 'on' ? t('boolOff') : name(false)}</MenuItem>
      </TextField>
    );
  }
  const numeric = reading.kind === 'number';
  return (
    <>
      <TextField select label={t('operator')} value={trigger.operator} sx={{ minWidth: 170 }}
        onChange={event => onChange({ ...trigger, operator: event.target.value as ReadingTrigger['operator'] })}>
        {(numeric ? ['gt', 'lt'] as const : ['eq', 'ne'] as const).map(operator => (
          <MenuItem key={operator} value={operator}>{t(`op_${operator}`)}</MenuItem>
        ))}
      </TextField>
      {numeric && (
        <TextField type="number" label={reading.unit ? `${t('value')} (${reading.unit})` : t('value')} value={trigger.value as number}
          sx={{ maxWidth: 200 }} error={!!errors['trigger.value']} helperText={errors['trigger.value']} data-testid="reading-value"
          onChange={event => onChange({ ...trigger, value: Number(event.target.value) })} />
      )}
      {reading.kind === 'enum' && (
        <TextField select label={t('readingValue')} value={String(trigger.value)} sx={{ minWidth: 200 }} data-testid="reading-value"
          error={!!errors['trigger.value']} helperText={errors['trigger.value']}
          onChange={event => onChange({ ...trigger, value: event.target.value })}>
          {(reading.values ?? []).map(value => <MenuItem key={value} value={value}>{name(value)}</MenuItem>)}
        </TextField>
      )}
      {reading.kind === 'text' && (
        <TextField label={t('readingText')} value={String(trigger.value)} sx={{ minWidth: 200 }} data-testid="reading-value"
          error={!!errors['trigger.value']} helperText={errors['trigger.value']} slotProps={{ htmlInput: { maxLength: 200 } }}
          onChange={event => onChange({ ...trigger, value: event.target.value })} />
      )}
    </>
  );
}

function TriggerEditor({ catalog, trigger, isAdmin, onChange, errors }: {
  catalog: CatalogController[]; trigger: AutomationTrigger; isAdmin: boolean; onChange: (trigger: AutomationTrigger) => void; errors: Record<string, string>;
}) {
  const t = useMessages(automationMessages);
  const { item } = useAccountText();
  const { language } = useI18n();
  const words = useWords();
  // A device's value: one of its usual ones ("device") or any channel's reading or state ("reading"), on one screen.
  const onDevice = trigger.type === 'device' || trigger.type === 'reading';
  const kind = onDevice ? kindOf(catalog, trigger.target, trigger.device_id) : null;
  const chosen = onDevice ? catalog.find(entry => entry.target === trigger.target)?.devices.find(device => device.id === trigger.device_id) : undefined;
  // Every channel whose button reports events (a Shelly push-button input…): what a "button press" can watch.
  const buttons = catalog.flatMap(controller => controller.devices.flatMap(entry => (entry.channels ?? [])
    .filter(channel => channel.events?.length).map(channel => ({ target: controller.target, deviceId: entry.id, channel: channel.index,
      events: channel.events!, label: `${item(controller.target, entry.name)} · ${channel.name ?? channel.index}` }))));
  const buttonKey = (target: string, deviceId: string, channel: number) => `${target}|${deviceId}|${channel}`;
  const propertiesOf = (deviceKind: string | null, target: string, deviceId: string) => (Object.keys(PROPERTIES) as TriggerProperty[])
    .filter(prop => (!PROPERTIES[prop].kinds || (deviceKind && PROPERTIES[prop].kinds!.includes(deviceKind)))
      && (prop !== 'power_w' || !!catalog.find(entry => entry.target === target)?.devices.find(device => device.id === deviceId)?.metered)
      && (prop !== 'brightness' || dimmableOf(catalog, target, deviceId)));
  const properties = onDevice ? propertiesOf(kind, trigger.target, trigger.device_id) : [];
  // Its channels' readings and states besides the usual values above them.
  const readingsFor = (device: CatalogDevice | undefined, deviceKind: string | null, shown: TriggerProperty[]) => {
    const all = device?.readings ?? [];
    const first = Math.min(...all.map(entry => entry.channel));
    return all.filter(entry => !classicReading(deviceKind, first, entry, shown));
  };
  const readings = readingsFor(chosen, kind, properties);
  const reading = trigger.type === 'reading' ? chosen?.readings?.find(entry => readingKey(entry) === readingKey(trigger)) : undefined;

  function changeType(type: AutomationTrigger['type']) {
    const days = trigger.days;
    if (type === 'time') onChange({ type, at: '22:00', days });
    else if (type === 'sun') onChange({ type, event: 'sunset', offset_minutes: 0, days });
    else if (type === 'controller') onChange({ type, target: catalog[0]?.target ?? '', for_minutes: 5, days });
    else if (type === 'event') {
      const first = buttons[0];
      onChange({ type, target: first?.target ?? '', device_id: first?.deviceId ?? '', channel: first?.channel ?? 0,
        event: first?.events[0] ?? 'single_push', days });
    }
    else if (type === 'system') onChange({ type, target: machines(catalog)[0]?.target ?? '', property: 'cpu_temp_c',
      operator: 'gt', value: SYSTEM_PROPERTIES.cpu_temp_c.value, for_minutes: 10, days });
    else onChange({ type: 'device', target: '', device_id: '', property: 'on', operator: 'eq', value: true, for_minutes: 0, days });
  }

  return (
    <Stack spacing={2}>
      <TextField select label={t('triggerType')} value={trigger.type === 'reading' ? 'device' : trigger.type} sx={{ maxWidth: 320 }}
        onChange={event => changeType(event.target.value as AutomationTrigger['type'])}>
        {(['time', 'sun', 'device', 'event', 'controller', 'system'] as const)
          .filter(type => (type !== 'system' || isAdmin || trigger.type === 'system') && (type !== 'event' || buttons.length > 0 || trigger.type === 'event'))
          .map(type => <MenuItem key={type} value={type}>{t(`trigger_${type}`)}</MenuItem>)}
      </TextField>
      {trigger.type === 'time' && (
        <TextField type="time" label={t('at')} value={trigger.at} sx={{ maxWidth: 200 }} error={!!errors['trigger.at']} helperText={errors['trigger.at']}
          slotProps={{ inputLabel: { shrink: true } }} onChange={event => onChange({ ...trigger, at: event.target.value })} />
      )}
      {trigger.type === 'sun' && (
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
          <TextField select label={t('sunEvent')} value={trigger.event} sx={{ minWidth: 200 }}
            onChange={event => onChange({ ...trigger, event: event.target.value as 'sunrise' | 'sunset' })}>
            <MenuItem value="sunrise">{t('sunrise')}</MenuItem>
            <MenuItem value="sunset">{t('sunset')}</MenuItem>
          </TextField>
          <TextField type="number" label={t('offsetMinutes')} value={trigger.offset_minutes} sx={{ maxWidth: 220 }}
            helperText={errors['trigger.offset_minutes'] ?? t('offsetHint')} error={!!errors['trigger.offset_minutes']}
            slotProps={{ htmlInput: { min: -180, max: 180, step: 5 } }}
            onChange={event => onChange({ ...trigger, offset_minutes: Math.round(Number(event.target.value) || 0) })} />
        </Stack>
      )}
      {trigger.type === 'event' && (buttons.length ? (
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
          <TextField select label={t('eventButton')} value={buttonKey(trigger.target, trigger.device_id, trigger.channel)} sx={{ minWidth: 280 }}
            error={!!errors['trigger.device']} helperText={errors['trigger.device']}
            onChange={event => {
              const chosen = buttons.find(entry => buttonKey(entry.target, entry.deviceId, entry.channel) === event.target.value);
              if (chosen) onChange({ ...trigger, target: chosen.target, device_id: chosen.deviceId, channel: chosen.channel,
                event: chosen.events.includes(trigger.event) ? trigger.event : chosen.events[0] });
            }}>
            {buttons.map(entry => (
              <MenuItem key={buttonKey(entry.target, entry.deviceId, entry.channel)} value={buttonKey(entry.target, entry.deviceId, entry.channel)}>
                {entry.label}
              </MenuItem>
            ))}
          </TextField>
          <TextField select label={t('eventKind')} value={trigger.event} sx={{ minWidth: 200 }}
            error={!!errors['trigger.event']} helperText={errors['trigger.event']}
            onChange={event => onChange({ ...trigger, event: event.target.value })}>
            {(buttons.find(entry => buttonKey(entry.target, entry.deviceId, entry.channel)
              === buttonKey(trigger.target, trigger.device_id, trigger.channel))?.events ?? [trigger.event]).map(name => (
              <MenuItem key={name} value={name}>{t(`ev_${name}` as Key)}</MenuItem>
            ))}
          </TextField>
        </Stack>
      ) : <Typography variant="body2" color="text.secondary">{t('eventNoButtons')}</Typography>)}
      {onDevice && (
        <>
          <DeviceSelect catalog={catalog} kinds={null} label={t('device')} error={errors['trigger.device']}
            value={trigger.device_id ? deviceKey(trigger.target, trigger.device_id) : ''}
            onChange={key => {
              const [target, deviceId] = key.split('|');
              const nextKind = kindOf(catalog, target, deviceId);
              const numeric = nextKind === 'weather_station';
              const climate = nextKind === 'climate';
              // A key finder: "carried out of range" (keys left behind) is what one usually wants.
              const finder = nextKind === 'key_finder';
              const property: TriggerProperty = numeric ? 'temperature_c' : climate ? 'room_temperature_c' : finder ? 'in_range' : 'on';
              const base = { target, device_id: deviceId, for_minutes: trigger.for_minutes, days: trigger.days, schedule: trigger.schedule ?? null };
              // A device without an on/off of its own (a sensor, a cover, a vacuum): its first reading.
              const next = catalog.find(entry => entry.target === target)?.devices.find(device => device.id === deviceId);
              const first = readingsFor(next, nextKind, propertiesOf(nextKind, target, deviceId))[0];
              if (!propertiesOf(nextKind, target, deviceId).includes(property) && first) onChange(readingTrigger(base, first));
              else onChange({ type: 'device', ...base, property, operator: numeric || climate ? 'gt' : 'eq', value: numeric ? 30 : climate ? 27 : !finder });
            }} />
          {trigger.device_id && (
            <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
              <TextField select label={t('property')} sx={{ minWidth: 220 }} error={!!errors['trigger.property']}
                helperText={errors['trigger.property']} data-testid="trigger-property"
                value={trigger.type === 'reading' ? `r|${readingKey(trigger)}` : `p|${trigger.property}`}
                onChange={event => {
                  const base = { target: trigger.target, device_id: trigger.device_id, for_minutes: trigger.for_minutes, days: trigger.days,
                    schedule: trigger.schedule ?? null };
                  const [which, ...rest] = event.target.value.split('|');
                  if (which === 'r') {
                    const next = readings.find(entry => readingKey(entry) === rest.join('|'));
                    if (next) onChange(readingTrigger(base, next));
                    return;
                  }
                  const property = rest[0] as TriggerProperty;
                  const bool = PROPERTIES[property].bool;
                  onChange({ type: 'device', ...base, property, operator: bool ? 'eq' : 'gt', value: bool ? !(property === 'online' || property === 'in_range') : 0 });
                }}>
                {properties.map(prop => <MenuItem key={prop} value={`p|${prop}`}>{t(`prop_${prop}`)}</MenuItem>)}
                {readings.length > 0 && <ListSubheader>{t('readingsHeader')}</ListSubheader>}
                {readings.map(entry => (
                  <MenuItem key={readingKey(entry)} value={`r|${readingKey(entry)}`}>{readingName(chosen!, entry, language, words, t('prop_on'))}</MenuItem>
                ))}
                {trigger.type === 'reading' && !reading && (
                  <MenuItem value={`r|${readingKey(trigger)}`}>{trigger.capability} · {trigger.property}</MenuItem>
                )}
              </TextField>
              {trigger.type === 'reading' ? (
                <ReadingValue trigger={trigger} reading={reading} device={chosen} errors={errors} onChange={onChange} />
              ) : PROPERTIES[trigger.property].bool ? (
                <TextField select label={t('boolValue')} value={trigger.value ? 'true' : 'false'} sx={{ minWidth: 200 }}
                  onChange={event => onChange({ ...trigger, value: event.target.value === 'true' })}>
                  <MenuItem value="true">{t(trigger.property === 'online' ? 'boolOnline' : trigger.property === 'in_range' ? 'boolInRange' : 'boolOn')}</MenuItem>
                  <MenuItem value="false">{t(trigger.property === 'online' ? 'boolOffline' : trigger.property === 'in_range' ? 'boolOutOfRange' : 'boolOff')}</MenuItem>
                </TextField>
              ) : (
                <>
                  <TextField select label={t('operator')} value={trigger.operator} sx={{ minWidth: 170 }}
                    onChange={event => onChange({ ...trigger, operator: event.target.value as 'gt' | 'lt' })}>
                    <MenuItem value="gt">{t('op_gt')}</MenuItem>
                    <MenuItem value="lt">{t('op_lt')}</MenuItem>
                  </TextField>
                  <TextField type="number" label={t('value')} value={trigger.value as number} sx={{ maxWidth: 160 }}
                    error={!!errors['trigger.value']} helperText={errors['trigger.value']}
                    onChange={event => onChange({ ...trigger, value: Number(event.target.value) })} />
                </>
              )}
            </Stack>
          )}
        </>
      )}
      {trigger.type === 'controller' && (
        <TextField select label={t('controller')} value={trigger.target} sx={{ maxWidth: 360 }} error={!!errors['trigger.target']}
          helperText={errors['trigger.target']} onChange={event => onChange({ ...trigger, target: event.target.value })}>
          {catalog.map(controller => <MenuItem key={controller.target} value={controller.target}>{item(controller.target, controller.name)}</MenuItem>)}
        </TextField>
      )}
      {trigger.type === 'system' && (
        <>
          <TextField select label={t('controller')} value={trigger.target} sx={{ maxWidth: 360 }} error={!!errors['trigger.target']}
            helperText={errors['trigger.target']} onChange={event => onChange({ ...trigger, target: event.target.value })}>
            {machines(catalog).map(controller => <MenuItem key={controller.target} value={controller.target}>{item(controller.target, controller.name)}</MenuItem>)}
          </TextField>
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
            <TextField select label={t('property')} value={trigger.property} sx={{ minWidth: 220 }} error={!!errors['trigger.property']}
              helperText={errors['trigger.property']}
              onChange={event => {
                const property = event.target.value as SystemProperty;
                const { operator, value } = SYSTEM_PROPERTIES[property];
                onChange({ ...trigger, property, operator, value });
              }}>
              {(Object.keys(SYSTEM_PROPERTIES) as SystemProperty[]).map(prop => <MenuItem key={prop} value={prop}>{t(`sysLabel_${prop}`)}</MenuItem>)}
            </TextField>
            <TextField select label={t('operator')} value={trigger.operator} sx={{ minWidth: 170 }}
              onChange={event => onChange({ ...trigger, operator: event.target.value as 'gt' | 'lt' })}>
              <MenuItem value="gt">{t('op_gt')}</MenuItem>
              <MenuItem value="lt">{t('op_lt')}</MenuItem>
            </TextField>
            <TextField type="number" label={t('value')} value={trigger.value} sx={{ maxWidth: 160 }}
              error={!!errors['trigger.value']} helperText={errors['trigger.value']}
              slotProps={{ htmlInput: { min: SYSTEM_PROPERTIES[trigger.property].min, max: SYSTEM_PROPERTIES[trigger.property].max } }}
              onChange={event => onChange({ ...trigger, value: Number(event.target.value) })} />
          </Stack>
          <Typography variant="body2" color="text.secondary">{t('systemTriggerHint')}</Typography>
        </>
      )}
      {(onDevice || trigger.type === 'controller' || trigger.type === 'system') && (
        <TextField type="number" label={t('forMinutes')} value={trigger.for_minutes} sx={{ maxWidth: 240 }}
          helperText={errors['trigger.for_minutes'] ?? t('forMinutesHint')} error={!!errors['trigger.for_minutes']}
          slotProps={{ htmlInput: { min: 0, max: 1440 } }}
          onChange={event => onChange({ ...trigger, for_minutes: Math.max(0, Math.round(Number(event.target.value) || 0)) })} />
      )}
      {onDevice || trigger.type === 'event' || trigger.type === 'controller' || trigger.type === 'system' ? (
        // A condition: the hours of the week it may start in (mixed opening hours); the days follow from them.
        <WeekHoursGrid value={trigger.schedule ?? null} days={trigger.days}
          error={errors['trigger.schedule'] ?? errors['trigger.days']}
          onChange={({ schedule, days }) => onChange({ ...trigger, schedule, days })} />
      ) : (
        <DayPicker value={trigger.days} onChange={days => onChange({ ...trigger, days })} error={errors['trigger.days']} />
      )}
    </Stack>
  );
}

/** Tomorrow 08:00 by the central's clock ("YYYY-MM-DDTHH:MM"), the default of a new "wait until". */
function tomorrowMorning(now?: string) {
  const base = now ? new Date(`${now}:00`) : new Date();
  base.setDate(base.getDate() + 1);
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${base.getFullYear()}-${pad(base.getMonth() + 1)}-${pad(base.getDate())}T08:00`;
}

function ActionEditor({ catalog, users, scenes: allScenes, action, isAdmin, onChange, onRemove, error, timezone }: {
  catalog: CatalogController[]; users: AdminUser[]; scenes: Scene[]; action: AutomationAction; isAdmin: boolean;
  onChange: (action: AutomationAction) => void; onRemove?: () => void; error?: string;
  timezone?: AutomationsData['timezone'];
}) {
  const t = useMessages(automationMessages);
  // Only scenes the user may run themselves can be part of their automation.
  const scenes = allScenes.filter(scene => scene.runnable);
  function changeType(type: AutomationAction['type']) {
    if (type === 'device') onChange(emptyDeviceAction());
    else if (type === 'tag') onChange(emptyTagAction(catalog));
    else if (type === 'scene') onChange({ type, scene_id: scenes[0]?.id ?? '' });
    else if (type === 'wait') onChange({ type, amount: 5, unit: 'min' });
    else if (type === 'wait_until') onChange({ type, at: tomorrowMorning(timezone?.now) });
    else if (type === 'setting') { const first = firstSetting(catalog); if (first) onChange(first); }
    else onChange({ type, recipients: isAdmin ? 'admins' : 'self', message: '' });
  }
  // Cameras that take a kept picture (their "snapshot" action): one may go with a notification.
  const cameras = catalog.flatMap(controller => controller.devices
    .filter(device => device.features?.some(feature => feature.capability === 'camera' && feature.action === 'snapshot'))
    .map(device => ({ target: controller.target, controller: controller.name, device })));
  const recipientMode = action.type !== 'notify' ? 'self'
    : action.recipients === 'admins' || action.recipients === 'self' ? action.recipients : 'users';
  return (
    <Card variant="outlined" sx={{ p: 2 }}>
      <Stack spacing={2}>
        <Stack direction="row" spacing={1} alignItems="center">
          <TextField select size="small" label={t('actionType')} value={action.type} sx={{ minWidth: 220 }}
            onChange={event => changeType(event.target.value as AutomationAction['type'])}>
            <MenuItem value="device">{t('action_device')}</MenuItem>
            <MenuItem value="tag">{t('action_tag_menu')}</MenuItem>
            <MenuItem value="scene" disabled={!scenes.length}>{t('action_scene')}</MenuItem>
            <MenuItem value="notify">{t('action_notify')}</MenuItem>
            <MenuItem value="wait">{t('action_wait')}</MenuItem>
            <MenuItem value="wait_until">{t('action_wait_until')}</MenuItem>
            <MenuItem value="setting" disabled={!firstSetting(catalog)}>{t('action_setting')}</MenuItem>
          </TextField>
          <Box sx={{ flex: 1 }} />
          {onRemove && <Tooltip title={t('removeRow')}><IconButton aria-label={t('removeRow')} onClick={onRemove}><DeleteOutline /></IconButton></Tooltip>}
        </Stack>
        {error && action.type !== 'device' && action.type !== 'tag' && <Alert severity="error">{error}</Alert>}
        {action.type === 'tag' && <TagStateRow catalog={catalog} action={action} onChange={onChange} error={error} />}
        {action.type === 'device' && <DeviceStateRow catalog={catalog} action={action} onChange={onChange} error={error} />}
        {action.type === 'setting' && <SettingRow catalog={catalog} action={action} onChange={onChange} />}
        {action.type === 'scene' && (
          <TextField select label={t('scene')} value={action.scene_id} sx={{ maxWidth: 360 }}
            onChange={event => onChange({ ...action, scene_id: event.target.value })}>
            {scenes.map(scene => <MenuItem key={scene.id} value={scene.id}>{scene.name}</MenuItem>)}
          </TextField>
        )}
        {action.type === 'wait' && (
          <Box>
            <Stack direction="row" spacing={1.5}>
              <TextField type="number" label={t('waitAmount')} value={action.amount} sx={{ width: 140 }}
                slotProps={{ htmlInput: { min: 1, step: 1 } }}
                onChange={event => onChange({ ...action, amount: Math.max(0, Math.round(Number(event.target.value) || 0)) })} />
              <TextField select label={t('waitUnit')} value={action.unit} sx={{ minWidth: 160 }}
                onChange={event => onChange({ ...action, unit: event.target.value as 's' | 'min' | 'h' })}>
                <MenuItem value="s">{t('unit_s')}</MenuItem>
                <MenuItem value="min">{t('unit_min')}</MenuItem>
                <MenuItem value="h">{t('unit_h')}</MenuItem>
              </TextField>
            </Stack>
            <Typography variant="body2" color="text.secondary" mt={1}>{t('waitHint')} {t('waitLostHint')}</Typography>
          </Box>
        )}
        {action.type === 'wait_until' && (
          <Box>
            <TextField type="datetime-local" label={t('waitUntil')} value={action.at} sx={{ maxWidth: 280 }}
              slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: timezone?.now } }}
              onChange={event => onChange({ ...action, at: event.target.value.slice(0, 16) })}
              helperText={t('waitUntilHint', { offset: timezone?.offset ?? '' })} />
            <Typography variant="body2" color="text.secondary" mt={1}>{t('waitLostHint')}</Typography>
          </Box>
        )}
        {action.type === 'notify' && (
          <>
            {isAdmin ? (
              <Box>
                <Typography variant="body2" color="text.secondary">{t('recipients')}</Typography>
                <RadioGroup row value={recipientMode}
                  onChange={event => onChange({ ...action, recipients: event.target.value === 'users' ? [] : event.target.value as 'admins' | 'self' })}>
                  <FormControlLabel value="self" control={<Radio />} label={t('recipientsSelf')} />
                  <FormControlLabel value="admins" control={<Radio />} label={t('recipientsAdmins')} />
                  <FormControlLabel value="users" control={<Radio />} label={t('recipientsUsers')} />
                </RadioGroup>
              </Box>
            ) : (
              <Typography variant="body2" color="text.secondary">{t('notifySelfOnly')}</Typography>
            )}
            {recipientMode === 'users' && Array.isArray(action.recipients) && (
              <TextField select label={t('users')} sx={{ maxWidth: 420 }}
                slotProps={{ select: { multiple: true, renderValue: selected =>
                  (selected as string[]).map(id => users.find(user => user.id === id)?.name ?? id).join(', ') } }}
                value={action.recipients} onChange={event => onChange({ ...action, recipients: event.target.value as unknown as string[] })}>
                {users.map(user => <MenuItem key={user.id} value={user.id}>{user.name} ({user.email})</MenuItem>)}
              </TextField>
            )}
            <TextField label={t('message')} value={action.message} multiline minRows={2} helperText={t('messageHint')}
              slotProps={{ htmlInput: { maxLength: 300 } }} onChange={event => onChange({ ...action, message: event.target.value })} />
            {cameras.length > 0 && (
              <TextField select label={t('notifyCamera')} sx={{ maxWidth: 420 }} helperText={t('notifyCameraHint')}
                slotProps={{ htmlInput: { 'data-testid': 'notify-camera' } }}
                value={action.camera ? `${action.camera.target}|${action.camera.device_id}` : ''}
                onChange={event => {
                  const [target, device_id] = event.target.value.split('|');
                  onChange({ ...action, camera: event.target.value ? { target, device_id } : null });
                }}>
                <MenuItem value="">{t('notifyCameraNone')}</MenuItem>
                {cameras.map(camera => (
                  <MenuItem key={`${camera.target}|${camera.device.id}`} value={`${camera.target}|${camera.device.id}`}>
                    {camera.device.name} · {camera.controller}
                  </MenuItem>
                ))}
              </TextField>
            )}
          </>
        )}
      </Stack>
    </Card>
  );
}

function AutomationEditor({ api, catalog, users, scenes, initial, isAdmin, onClose, onSaved, timezone, submit }: {
  api: CentralApi; catalog: CatalogController[]; users: AdminUser[]; scenes: Scene[]; initial: AutomationInput; isAdmin: boolean;
  onClose: () => void; onSaved: (data: AutomationsData) => void; timezone?: AutomationsData['timezone'];
  /** Saving an AI's proposal as edited (instead of saving the automation directly). */
  submit?: (input: AutomationInput) => Promise<AutomationsData>;
}) {
  const t = useMessages(automationMessages);
  const text = useAutomationText(catalog, users, scenes);
  const fullScreen = useFullScreenDialog();
  const [draft, setDraft] = useState(initial);
  const [failure, setFailure] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const errors = text.fieldErrors(failure);
  const guard = useLoopGuard();

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      // A loop (or one the central stopped) is saved only with a limit its owner sets in the guard's dialog.
      const saved = await guard.save(draft, input => (submit ? submit(input) : api.saveAutomation(input)));
      if (saved) onSaved(saved);
    } catch (reason) {
      setFailure(reason);
    } finally {
      setBusy(false);
    }
  }

  const general = failure === undefined ? undefined : !Object.keys(errors).length ? text.error(failure) : errors.actions;
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="md" fullScreen={fullScreen} PaperProps={{ component: 'form', onSubmit: save }}>
      {guard.dialog}
      <DialogTitle>{initial.id ? t('editAutomation') : t('newAutomation')}</DialogTitle>
      <DialogContent>
        <Stack spacing={3} pt={1}>
          {general && <Alert severity="error">{general}</Alert>}
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2} alignItems={{ sm: 'center' }}>
            <TextField label={t('sceneName')} value={draft.name} autoFocus sx={{ flex: 1, maxWidth: 420 }}
              error={!!errors.name} helperText={errors.name} slotProps={{ htmlInput: { maxLength: 80 } }}
              onChange={event => setDraft({ ...draft, name: event.target.value })} />
            <FormControlLabel control={<Switch checked={draft.enabled} onChange={event => setDraft({ ...draft, enabled: event.target.checked })} />}
              label={t(draft.enabled ? 'enabled' : 'disabled')} />
          </Stack>
          <Box>
            <Typography variant="h6" component="h3" mb={1.5}>{t('whenTitle')}</Typography>
            <TriggerEditor catalog={catalog} trigger={draft.trigger} errors={errors} isAdmin={isAdmin}
              onChange={trigger => setDraft({ ...draft, trigger })} />
          </Box>
          <Box>
            <Typography variant="h6" component="h3" mb={1.5}>{t('thenTitle')}</Typography>
            <Stack spacing={1.5}>
              {draft.actions.map((action, index) => (
                <ActionEditor key={index} catalog={catalog} users={users} scenes={scenes} action={action} isAdmin={isAdmin}
                  timezone={timezone}
                  error={errors[`actions.${index}`]}
                  onChange={next => setDraft({ ...draft, actions: draft.actions.map((item, i) => (i === index ? next : item)) })}
                  onRemove={draft.actions.length > 1 ? () => setDraft({ ...draft, actions: draft.actions.filter((_, i) => i !== index) }) : undefined} />
              ))}
              <Box>
                <Button startIcon={<Add />} disabled={draft.actions.length >= 20}
                  onClick={() => setDraft({ ...draft, actions: [...draft.actions, emptyDeviceAction()] })}>{t('addAction')}</Button>
              </Box>
            </Stack>
          </Box>
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{t('cancel')}</Button>
        <Button type="submit" variant="contained" disabled={busy || !draft.name.trim()}>{t('save')}</Button>
      </DialogActions>
    </Dialog>
  );
}

function triggerIcon(trigger: AutomationTrigger) {
  if (trigger.type === 'time') return <AccessTimeOutlined color="primary" />;
  if (trigger.type === 'sun') return <WbTwilightOutlined color="primary" />;
  if (trigger.type === 'controller') return <CloudOffOutlined color="warning" />;
  if (trigger.type === 'system') return <DeveloperBoardOutlined color="warning" />;
  return <NotificationsActiveOutlined color="warning" />;
}

function RunsList({ runs, text }: { runs: AutomationRun[]; text: ReturnType<typeof useAutomationText> }) {
  const { t } = text;
  return (
    <Card component="section" aria-label={t('runsTitle')} sx={{ p: { xs: 2, sm: 2.5 } }}>
      <Typography variant="h6" component="h2" mb={1}>{t('runsTitle')}</Typography>
      {runs.length === 0 && <Typography color="text.secondary">{t('noRuns')}</Typography>}
      <Stack divider={<Divider />}>
        {runs.slice(0, 15).map(run => {
          const failed = run.results.filter(result => !result.ok);
          return (
            <Stack key={run.id} direction="row" spacing={1.5} alignItems="flex-start" py={1}>
              {run.ok ? <CheckCircleOutline color="success" fontSize="small" sx={{ mt: 0.25 }} /> : <ErrorOutline color="error" fontSize="small" sx={{ mt: 0.25 }} />}
              <Box sx={{ minWidth: 0 }}>
                <Typography variant="body2"><b>{run.name}</b> · {text.dateTime(run.started_at)} · {
                  run.started_by === 'trigger' ? t('byTrigger') : t('byUser', { name: run.started_by })}</Typography>
                {failed.length > 0 && <Typography variant="caption" color="error">{failed.map(text.resultText).join('; ')}</Typography>}
              </Box>
            </Stack>
          );
        })}
      </Stack>
    </Card>
  );
}

export function LocationCard({ api, data, onSaved, text }: {
  api: CentralApi; data: AutomationsData; onSaved: (data: AutomationsData) => void; text: ReturnType<typeof useAutomationText>;
}) {
  const { t } = text;
  const [latitude, setLatitude] = useState(String(data.location.latitude));
  const [longitude, setLongitude] = useState(String(data.location.longitude));
  const [failure, setFailure] = useState<unknown>();
  const [saved, setSaved] = useState(false);
  const errors = text.fieldErrors(failure);
  const dirty = latitude !== String(data.location.latitude) || longitude !== String(data.location.longitude);
  return (
    <Card component="section" aria-label={t('locationTitle')} sx={{ p: { xs: 2, sm: 2.5 } }}>
      <Typography variant="h6" component="h2">{t('locationTitle')}</Typography>
      <Typography variant="body2" color="text.secondary" mb={2}>
        {data.sun.sunrise && data.sun.sunset ? t('sunToday', { sunrise: text.time(data.sun.sunrise), sunset: text.time(data.sun.sunset) }) : t('sunNone')}
        {' '}{t('locationHint')}
      </Typography>
      <Stack component="form" direction={{ xs: 'column', sm: 'row' }} spacing={2} alignItems={{ sm: 'flex-start' }}
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          api.setAutomationLocation(Number(latitude), Number(longitude)).then(next => { onSaved(next); setFailure(undefined); setSaved(true); }, setFailure);
        }}>
        <TextField size="small" type="number" label={t('latitude')} value={latitude} onChange={event => { setLatitude(event.target.value); setSaved(false); }}
          error={!!errors.latitude} helperText={errors.latitude} slotProps={{ htmlInput: { step: 'any' } }} />
        <TextField size="small" type="number" label={t('longitude')} value={longitude} onChange={event => { setLongitude(event.target.value); setSaved(false); }}
          error={!!errors.longitude} helperText={errors.longitude} slotProps={{ htmlInput: { step: 'any' } }} />
        <Button type="submit" variant="outlined" disabled={!dirty}>{t('save')}</Button>
        {saved && !dirty && <Typography variant="body2" color="success.main" sx={{ alignSelf: 'center' }}>{t('locationSaved')}</Typography>}
      </Stack>
    </Card>
  );
}

/** Admin tab: automations and alerts; create from a template, edit, switch on/off, run now, delete. */
export function AutomationsPanel({ api, catalog, users, isAdmin, refreshKey, proposals = [] }: PanelProps) {
  const { data, setData, failure, setFailure } = useAutomationsData(api, refreshKey);
  const text = useAutomationText(catalog, users, data?.scenes ?? []);
  const { t } = text;
  const [menu, setMenu] = useState<HTMLElement | null>(null);
  const [editing, setEditing] = useState<AutomationInput>();
  const [proposal, setProposal] = useState<AiApproval>();
  const [toDelete, setToDelete] = useState<Automation>();
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState('');
  const templates = useMemo(() => [
    { kind: 'time' as const, icon: <AccessTimeOutlined />, label: t('templateTime'), hint: t('templateTimeHint') },
    { kind: 'sun' as const, icon: <WbTwilightOutlined />, label: t('templateSun'), hint: t('templateSunHint') },
    { kind: 'alert' as const, icon: <SensorsOutlined />, label: t('templateAlert'), hint: t('templateAlertHint') },
    { kind: 'offline' as const, icon: <CloudOffOutlined />, label: t('templateOffline'), hint: t('templateOfflineHint') },
    // The controllers' own data is for admins only.
    ...(isAdmin ? [{ kind: 'health' as const, icon: <DeveloperBoardOutlined />, label: t('templateHealth'), hint: t('templateHealthHint') }] : []),
  ], [t, isAdmin]);
  // Hooks before the early return below (it would change their order between renders).
  const guard = useLoopGuard();

  if (!data) return failure ? <Alert severity="error">{text.error(failure)}</Alert> : <Box sx={{ display: 'grid', placeItems: 'center', py: 6 }}><CircularProgress /></Box>;

  const act = async (id: string, action: () => Promise<AutomationsData>, done?: string) => {
    setBusy(id);
    try {
      setData(await action());
      if (done) setNotice(done);
    } catch (reason) {
      setFailure(reason);
    } finally {
      setBusy('');
    }
  };
  const toInput = (automation: Automation): AutomationInput =>
    ({ id: automation.id, name: automation.name, enabled: automation.enabled, trigger: automation.trigger, actions: automation.actions,
       loop_limit: automation.loop_limit ?? null });

  let list: ReactNode;
  if (data.automations.length === 0) {
    list = <Card sx={{ p: 3 }}><Typography color="text.secondary">{t('noAutomations')}</Typography></Card>;
  } else {
    list = data.automations.map(automation => (
      <Card key={automation.id} component="section" aria-label={automation.name}
        sx={{ p: { xs: 2, sm: 2.5 }, opacity: automation.enabled ? 1 : 0.7 }}>
        <Stack direction="row" spacing={1.5} alignItems="flex-start">
          <Box sx={{ pt: 0.5 }}>{triggerIcon(automation.trigger)}</Box>
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Typography variant="h6" component="h3" noWrap>{automation.name}</Typography>
            <OwnerChips mine={automation.mine} ownerName={automation.owner_name} aiSource={automation.ai_source} />
            <Typography variant="body2">{text.triggerText(automation.trigger)}</Typography>
            <Typography variant="body2" color="text.secondary">→ {automation.actions.map(text.actionText).join(' · ')}</Typography>
            <Stack direction="row" spacing={1} mt={1} flexWrap="wrap" useFlexGap alignItems="center">
              <RunChip ok={automation.last_ok} at={automation.last_run_at} text={text} />
              <LoopChips automation={automation} />
            </Stack>
          </Box>
          <Switch checked={automation.enabled} disabled={busy === automation.id}
            slotProps={{ input: { 'aria-label': `${automation.name}: ${t(automation.enabled ? 'enabled' : 'disabled')}` } }}
            onChange={event => {
              const enabled = event.target.checked;
              void act(automation.id, async () =>
                (await guard.save({ ...toInput(automation), enabled }, input => api.saveAutomation(input))) ?? data);
            }} />
        </Stack>
        <Stack direction="row" spacing={1} mt={1.5} justifyContent="flex-end" flexWrap="wrap" useFlexGap>
          <Button size="small" startIcon={busy === automation.id ? <CircularProgress size={16} /> : <PlayArrow />} disabled={!!busy}
            onClick={() => void act(automation.id, () => api.runAutomation(automation.id), t('automationRan', { name: automation.name }))}>{t('runNow')}</Button>
          <Button size="small" startIcon={<EditOutlined />} onClick={() => setEditing(toInput(automation))}>{t('edit')}</Button>
          <Button size="small" color="error" startIcon={<DeleteOutline />} onClick={() => setToDelete(automation)}>{t('delete')}</Button>
        </Stack>
      </Card>
    ));
  }

  return (
    <Stack spacing={2}>
      {guard.dialog}
      <Stack direction="row" alignItems="flex-start" spacing={2} flexWrap="wrap" useFlexGap>
        <Box sx={{ flex: 1, minWidth: 240 }}>
          <Typography variant="h6" component="h2">{t('automationsTitle')}</Typography>
          <Typography variant="body2" color="text.secondary">{t('automationsIntro')}</Typography>
          {!isAdmin && <Typography variant="body2" color="text.secondary" mt={0.5}>{t('userRules')}</Typography>}
        </Box>
        <Button variant="contained" startIcon={<Add />} onClick={event => setMenu(event.currentTarget)}
          aria-haspopup="menu">{t('newAutomation')}</Button>
        <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)}
          anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }}>
          {templates.map(item => (
            <MenuItem key={item.kind} onClick={() => { setMenu(null); setEditing(template(item.kind, catalog, isAdmin)); }}>
              <ListItemIcon>{item.icon}</ListItemIcon>
              <ListItemText primary={item.label} secondary={item.hint} />
            </MenuItem>
          ))}
        </Menu>
      </Stack>
      {failure !== undefined && <Alert severity="error" onClose={() => setFailure(undefined)}>{text.error(failure)}</Alert>}
      <ProposalCards kind="automation" proposals={proposals} data={data} text={text} api={api}
        onDone={(next, done) => { setData(next); setNotice(done); }}
        onEdit={item => {
          const draft = item.summary.draft!;
          setProposal(item);
          setEditing({ name: draft.name, enabled: draft.enabled ?? true, trigger: draft.trigger!, actions: draft.actions,
                       loop_limit: draft.loop_limit ?? null });
        }} />
      {list}
      <RunsList runs={data.runs.filter(run => run.source === 'automation')} text={text} />
      {/* Today's sunrise and sunset (what the sun triggers use); where they are counted for is set in the settings. */}
      <Typography variant="body2" color="text.secondary">
        {data.sun.sunrise && data.sun.sunset ? t('sunToday', { sunrise: text.time(data.sun.sunrise), sunset: text.time(data.sun.sunset) }) : t('sunNone')}
        {data.can_edit_location ? ` ${t('locationInSettings')}` : ''}
      </Typography>
      {editing && (
        <AutomationEditor api={api} catalog={catalog} users={users} scenes={data.scenes} initial={editing} isAdmin={isAdmin}
          timezone={data.timezone}
          onClose={() => { setEditing(undefined); setProposal(undefined); }}
          submit={proposal && api.decideAiApproval ? async input => {
            const done = await api.decideAiApproval!(proposal.id, true, { ...input, id: undefined });
            if (done.status !== 'executed') throw new Error(JSON.stringify((done as { result?: unknown }).result ?? ''));
            return api.getAutomations();
          } : undefined}
          onSaved={next => { setData(next); setEditing(undefined); setProposal(undefined); setNotice(t('automationSaved')); }} />
      )}
      <DeleteDialog title={toDelete && t('deleteAutomationTitle', { name: toDelete.name })} onCancel={() => setToDelete(undefined)}
        onConfirm={() => {
          const automation = toDelete!;
          setToDelete(undefined);
          void act(automation.id, () => api.deleteAutomation(automation.id), t('automationDeleted'));
        }} />
      <Snackbar open={!!notice} autoHideDuration={5000} onClose={() => setNotice('')} message={notice}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }} />
    </Stack>
  );
}
