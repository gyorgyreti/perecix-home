import { uiLocale } from '../i18n';
/**
 * Layer 2: one component per catalogue capability, built from the layer-1 controls. Each knows its capability,
 * never the driver: every colour light gets the same light view, whoever made it. Sizes: the small, medium and
 * large tile, and `full` for the device's full view.
 */
import ArrowDownward from '@mui/icons-material/ArrowDownward';
import ArrowUpward from '@mui/icons-material/ArrowUpward';
import CenterFocusStrong from '@mui/icons-material/CenterFocusStrong';
import ErrorOutline from '@mui/icons-material/ErrorOutline';
import Home from '@mui/icons-material/Home';
import NotificationsActive from '@mui/icons-material/NotificationsActive';
import Pause from '@mui/icons-material/Pause';
import PlayArrow from '@mui/icons-material/PlayArrow';
import Stop from '@mui/icons-material/Stop';
import Battery20 from '@mui/icons-material/Battery20';
import Battery50 from '@mui/icons-material/Battery50';
import Battery80 from '@mui/icons-material/Battery80';
import BatteryChargingFull from '@mui/icons-material/BatteryChargingFull';
import BatteryFull from '@mui/icons-material/BatteryFull';
import PowerSettingsNew from '@mui/icons-material/PowerSettingsNew';
import type React from 'react';
import { ink, tint } from '../theme';
import { Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, Switch, TextField, Typography } from '@mui/material';
import { RoundChoice } from '../widgets/iconChoices';
import { useEffect, useRef, useState, type ComponentType } from 'react';
import { useMessages, type Translate } from '../i18n';
import { platformMessages } from '../messages';
import { ColorSwatches, ColorWheel, LightBrightness } from '../widgets/ColorWheel';
import { capabilityMessages, type CapabilityMessageKey } from './messages';
import { actions, baseType, properties, property, writable, type CapabilityV1, type PropertySpec,
  type PropertyValue } from './model';
import { formatValue, PropertyControl, useLiveSet, type SetValues } from './PropertyControl';
import { CameraView, eventName, PtzView, type CameraAccess } from './cameraViews';

export type ViewSize = 'small' | 'medium' | 'large' | 'full';

export interface CapabilityViewProps {
  item: CapabilityV1;
  /** The channel's (or device's) name, for screen readers. */
  name: string;
  size: ViewSize;
  disabled?: boolean;
  onSet: SetValues;
  onLive?: SetValues;
  onAction: (action: string, args: Record<string, PropertyValue>) => void;
  /** Names of values in the current language (a driver's animations, apps); default: the id made readable. */
  valueLabels?: Record<string, string>;
  /** Its power can be switched on while it is disabled for the rest (a TV in deep standby, woken over Cast). */
  wakeable?: boolean;
  /** Its device charges its battery (a vacuum, a camera): its battery is rechargeable, not a sensor's cell. */
  rechargeable?: boolean;
  /** A camera's pictures, bound to its device by the platform (see cameraViews.tsx). */
  camera?: CameraAccess;
  /** A camera's full view in two parts (a camera with more lenses: the pictures together, each lens's settings on a
   * tab): its picture with its buttons, or its settings, recordings and event pictures. Both when not given. */
  /** A camera's part: its picture, or its settings (all; or, of a camera with more lenses, the camera's own
   * ("common": on, motion, recording, preload, streams, copies) or one lens's ("lens": its picture's turn and flip)). */
  cameraPart?: 'picture' | 'settings' | 'common' | 'lens';
  /** A camera's pan, tilt and zoom (its channel's `ptz`): arrows over its full picture, its presets under it. */
  ptz?: { item: CapabilityV1; onAction: (action: string, args: Record<string, PropertyValue>) => void };
}

type T = Translate<CapabilityMessageKey>;

/** A light's link is asked to open ahead at most this often while the pointer is over its controls. */
const PREPARE_EVERY_MS = 5000;

/** The colour buttons on a tile (the full view shows them all). */
const TILE_SWATCHES = ['#ff0000', '#ffc800', '#00ff00', '#00ffff', '#0000ff', '#ffffff'];

export function propertyLabel(t: T, name: string) {
  const key = `prop.${name}` as CapabilityMessageKey;
  return key in capabilityMessages.hu ? t(key) : name;
}

/** Whether a device's battery is charged (a rechargeable battery): a vacuum's, a camera's, a home battery's beside an
 * inverter's power meters. Else it is a cell ("Elem"): a cell-powered sensor never measures power. */
export function hasRechargeableBattery(channels: { capabilities: { type: string }[] }[]) {
  return channels.some(channel => channel.capabilities.some(item =>
    item.type === 'vacuum' || item.type === 'camera' || item.type === 'power_meter'));
}

export function capabilityLabel(t: T, type: string, rechargeable = false) {
  const [base, sensorClass] = type.split(':');
  const key = (rechargeable && type === 'sensor:battery' ? 'sensor.battery_rechargeable'
    : sensorClass ? `sensor.${sensorClass}` : `cap.${base}`) as CapabilityMessageKey;
  return key in capabilityMessages.hu ? t(key) : type;
}

/** "rainbow_fade" -> "Rainbow fade" (a driver's own names come with its strings later). */
export const humanize = (id: string) => id.charAt(0).toUpperCase() + id.slice(1).replace(/_/g, ' ');

function Prop({ view, name, t }: { view: CapabilityViewProps; name: string; t: T }) {
  const pt = useMessages(platformMessages);
  const spec = property(view.item, name);
  if (!spec) return null;
  const ariaLabel = name === 'on' ? pt('switchLabel', { name: view.name })
    : name === 'brightness' ? pt('brightnessLabel', { name: view.name }) : `${view.name}: ${propertyLabel(t, name)}`;
  return (
    // On a tile the switch needs no "Bekapcsolva" beside it: the line above already says the state.
    <PropertyControl spec={spec} value={view.item.state[name]} label={name === 'on' && view.size !== 'full' ? '' : propertyLabel(t, name)}
      ariaLabel={ariaLabel}
      valueLabel={value => view.valueLabels?.[value] ?? humanize(value)}
      assumed={view.item.assumed} disabled={view.disabled} onSet={view.onSet} onLive={view.onLive} />
  );
}

function AssumedNote({ item, t }: { item: CapabilityV1; t: T }) {
  return item.assumed ? <Typography variant="caption" color="text.secondary">{t('assumed')}</Typography> : null;
}

/** The small tile's on/off switch, named "<name> switch" for screen readers. */
function SmallSwitch({ name, on, disabled, onSet }: { name: string; on: PropertyValue | undefined; disabled?: boolean;
  onSet: SetValues }) {
  const pt = useMessages(platformMessages);
  return (
    <Switch size="small" checked={on === true} disabled={disabled || on === null || on === undefined}
      inputProps={{ 'aria-label': pt('switchLabel', { name }) }} onChange={(_, checked) => onSet({ on: checked })} />
  );
}

// ---- switch ---------------------------------------------------------------------------------------------

function SwitchView(view: CapabilityViewProps) {
  const t = useMessages(capabilityMessages);
  if (view.size === 'small') {  // the tile's state line says on/off: here only the switch
    return (
      <Stack direction="row" justifyContent="flex-end">
        <SmallSwitch name={view.name} on={view.item.state.on} disabled={view.disabled} onSet={view.onSet} />
      </Stack>
    );
  }
  if (view.size === 'full') return <PowerHero view={view} t={t} />;
  return (
    <Stack gap={0.5}>
      <Prop view={view} name="on" t={t} />
    </Stack>
  );
}

/** A switch on a device's page: a large power sign lit when on, the state in words, and the switch. */
function PowerHero({ view, t, children }: { view: CapabilityViewProps; t: T; children?: React.ReactNode }) {
  const pt = useMessages(platformMessages);
  const spec = property(view.item, 'on');
  const on = view.item.state.on;
  if (!spec) return null;
  return (
    <Stack gap={2}>
      <Stack direction="row" alignItems="center" gap={2}>
        <Box aria-hidden sx={theme => ({
          width: 56, height: 56, borderRadius: '18px', display: 'grid', placeItems: 'center', flexShrink: 0,
          transition: 'all 200ms', color: on === true ? 'primary.main' : 'text.secondary',
          bgcolor: on === true ? tint(theme, 'primary', 0.16) : ink(theme, 0.06),
          boxShadow: on === true ? `0 0 0 1px ${tint(theme, 'primary', 0.3)}, 0 10px 30px -12px ${tint(theme, 'primary', 0.7)}` : 'none',
          '& svg': { fontSize: 28 },
        })}><PowerSettingsNew /></Box>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography variant="h5" component="p">
            {on === true ? t('stateOn') : on === false ? t('stateOff') : t('unknown')}
          </Typography>
          {view.item.assumed && <Typography variant="caption" color="text.secondary">{t('assumed')}</Typography>}
        </Box>
        <PropertyControl spec={spec} value={on} label="" ariaLabel={pt('switchLabel', { name: view.name })} assumed={view.item.assumed}
          disabled={view.disabled} onSet={view.onSet} onLive={view.onLive} />
      </Stack>
      {children}
    </Stack>
  );
}

// ---- light ----------------------------------------------------------------------------------------------

function LightView(view: CapabilityViewProps) {
  const t = useMessages(capabilityMessages);
  const { item, size, disabled, name } = view;
  const state = item.state;
  const modes = Array.isArray(item.options?.color_modes) ? (item.options!.color_modes as string[]) : ['onoff'];
  const colored = modes.some(mode => ['rgb', 'rgbw', 'rgbww'].includes(mode));
  const dimmable = colored || modes.includes('brightness') || modes.includes('color_temp');
  const off = state.on !== true;
  // A colour picked on a button shows at once (the device follows it live; the confirmation comes later).
  const [picked, setPicked] = useState<string | null>(null);
  useEffect(() => {
    if (picked === null) return;
    if (state.color === picked) { setPicked(null); return; }
    const timer = window.setTimeout(() => setPicked(null), 6000);
    return () => window.clearTimeout(timer);
  }, [picked, state.color]);
  const color = picked ?? (typeof state.color === 'string' ? state.color : '#ffffff');
  const brightness = typeof state.brightness === 'number' ? state.brightness : 100;
  const live = useLiveSet(view.onSet, view.onLive);
  const pick = (next: string) => { setPicked(next); live.tap({ color: next }); };
  // The pointer reaches the colour controls: the controller opens the device's link now, so the first colour
  // does not wait for it (a Bluetooth strip's link closes when idle and takes a second or two to open).
  const prepared = useRef(0);
  const prepare = () => {
    if (!view.onLive || disabled || Date.now() - prepared.current < PREPARE_EVERY_MS) return;
    prepared.current = Date.now();
    view.onLive({ prepare: true });
  };
  const warm = { onPointerEnter: prepare, onFocus: prepare, onTouchStart: prepare };
  const effect = property(item, 'effect');
  const hasEffects = !!effect && (effect.values?.length ?? 0) > 0;

  if (size === 'small') {
    // The tile has no room for labels: the state as text and the switch (two buttons when it cannot report).
    return (
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1}>
        {/* The tile's state line says on or off: here only how bright it is. */}
        <Typography variant="body2" color="text.secondary" noWrap>{!off && dimmable ? `${brightness}%` : null}</Typography>
        {item.assumed ? (
          <Stack direction="row" gap={0.5}>
            <Button size="small" variant="outlined" disabled={disabled} onClick={() => view.onSet({ on: true })}>{t('on')}</Button>
            <Button size="small" variant="outlined" disabled={disabled} onClick={() => view.onSet({ on: false })}>{t('off')}</Button>
          </Stack>
        ) : (
          <SmallSwitch name={name} on={state.on} disabled={disabled} onSet={view.onSet} />
        )}
      </Stack>
    );
  }
  if (size === 'medium' && colored) {
    // A 2×1 tile: the switch, then the quick colours spread over the rest of the row (the brightness is in the
    // large tile and the full view).
    return (
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={2} sx={{ mt: 0.5 }} {...warm}>
        <SmallSwitch name={name} on={state.on} disabled={disabled} onSet={view.onSet} />
        <ColorSwatches swatches={TILE_SWATCHES} color={color} disabled={disabled || off} size={22} onColor={pick} />
      </Stack>
    );
  }
  if (size === 'medium') {
    // A lamp without colours on a 2×1 tile: its brightness as text and the switch (the slider is in the large tile
    // and the full view).
    return (
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1} sx={{ mt: 0.5 }}>
        <Typography variant="h6" sx={{ fontVariantNumeric: 'tabular-nums' }} color={off ? 'text.secondary' : 'text.primary'}>
          {state.on === null || state.on === undefined ? t('unknown') : off ? t('off') : dimmable ? `${brightness}%` : t('on')}
        </Typography>
        <SmallSwitch name={name} on={state.on} disabled={disabled} onSet={view.onSet} />
      </Stack>
    );
  }
  return (
    <Stack gap={size === 'large' ? 1 : 1.5} {...(colored ? warm : {})}>
      <Prop view={view} name="on" t={t} />
      {colored && (size === 'large' || size === 'full') ? (
        <Stack direction="row" gap={2} alignItems="center" justifyContent="center"
          sx={size === 'full' ? { width: '100%', maxWidth: 420, mx: 'auto', py: 1 } : undefined}>
          <LightBrightness vertical name={name} color={color} brightness={brightness} disabled={disabled || off}
            onBrightness={level => live.commit({ brightness: level })}
            onBrightnessLive={level => live.drag({ brightness: level })} sx={{ height: size === 'full' ? 220 : 120 }} />
          <ColorWheel color={color} brightness={brightness} name={name} disabled={disabled || off}
            size={size === 'full' ? 240 : 128} swatches={[]}
            onColor={next => live.commit({ color: next })} onColorLive={next => live.drag({ color: next })} />
          <ColorSwatches column swatches={size === 'full' ? undefined : TILE_SWATCHES} color={color} disabled={disabled || off}
            onColor={pick} size={size === 'full' ? 22 : 18} />
        </Stack>
      ) : dimmable ? (
        <Prop view={view} name="brightness" t={t} />
      ) : null}
      {modes.includes('color_temp') && size === 'full' && <Prop view={view} name="color_temp" t={t} />}
      {modes.includes('white') && size === 'full' && <Prop view={view} name="white" t={t} />}
      {size === 'full' && hasEffects && (
        <Stack gap={1}>
          <Typography variant="body2">{propertyLabel(t, 'effect')}</Typography>
          <Stack direction="row" gap={0.75} flexWrap="wrap" useFlexGap>
            <Chip label={t('steady')} color={state.effect ? 'default' : 'primary'} disabled={disabled}
              onClick={() => live.tap({ effect: null })} />
            {(effect?.values ?? []).map(id => (
              <Chip key={id} label={view.valueLabels?.[id] ?? humanize(id)} disabled={disabled}
                color={state.effect === id ? 'primary' : 'default'} variant={state.effect === id ? 'filled' : 'outlined'}
                onClick={() => live.tap({ effect: id })} />
            ))}
          </Stack>
          {state.effect ? <Prop view={view} name="effect_speed" t={t} /> : null}
          {/* Only while the running animation has a background of its own. */}
          {typeof state.background_color === 'string' ? (
            <Box>
              <Typography variant="caption" color="text.secondary" component="div">{propertyLabel(t, 'background_color')}</Typography>
              <Prop view={view} name="background_color" t={t} />
            </Box>
          ) : null}
        </Stack>
      )}
      {size === 'full' && <AssumedNote item={item} t={t} />}
    </Stack>
  );
}

// ---- media ----------------------------------------------------------------------------------------------

function MediaView(view: CapabilityViewProps) {
  const t = useMessages(capabilityMessages);
  const { item, size, disabled } = view;
  const launch = actions(item).find(action => action.name === 'launch');
  const apps = launch?.args[0]?.values ?? [];
  if (size === 'full') {
    return (
      <PowerHero view={view.wakeable && view.item.state.on !== true ? { ...view, disabled: false } : view} t={t}>
        <Prop view={view} name="volume" t={t} />
        {item.state.on === true && item.state.app ? (
          <Typography variant="body2" color="text.secondary">{propertyLabel(t, 'app')}: {String(item.state.app)}</Typography>
        ) : null}
      </PowerHero>
    );
  }
  return (
    <Stack gap={1.25}>
      <Prop view={view.wakeable && view.item.state.on !== true ? { ...view, disabled: false } : view} name="on" t={t} />
      {size !== 'small' && <Prop view={view} name="volume" t={t} />}
      {size !== 'small' && item.state.on === true && item.state.app ? (
        <Typography variant="body2" color="text.secondary">{propertyLabel(t, 'app')}: {String(item.state.app)}</Typography>
      ) : null}
      {size === 'large' && apps.length > 0 && (
        <Stack direction="row" gap={1} flexWrap="wrap" useFlexGap>
          {apps.map(app => (
            <Chip key={app} label={view.valueLabels?.[app] ?? humanize(app)} disabled={disabled} onClick={() => view.onAction('launch', { app })} />
          ))}
        </Stack>
      )}
    </Stack>
  );
}

// ---- readings ---------------------------------------------------------------------------------------------

function Readings({ view, specs, t }: { view: CapabilityViewProps; specs: PropertySpec[]; t: T }) {
  return (
    <Stack gap={0.5}>
      {specs.map(spec => (
        <PropertyControl key={spec.name} spec={spec} value={view.item.state[spec.name]} label={propertyLabel(t, spec.name)}
          onSet={view.onSet} />
      ))}
    </Stack>
  );
}

function PowerMeterView(view: CapabilityViewProps) {
  const t = useMessages(capabilityMessages);
  const specs = properties(view.item).filter(spec => view.item.state[spec.name] !== undefined && view.item.state[spec.name] !== null);
  const power = property(view.item, 'power');
  if (view.size === 'small' && power) {
    return <Typography variant="body2" color="text.secondary">{formatValue(power, view.item.state.power, t)}</Typography>;
  }
  return <Readings view={view} specs={view.size === 'full' ? specs : specs.slice(0, 1)} t={t} />;
}

// A yes/no sensor says what it means ("Open", "No motion"), not on / off: [its word when true, when false].
const SENSOR_WORDS: Record<string, [CapabilityMessageKey, CapabilityMessageKey]> = {
  'sensor:contact': ['sensorOpen', 'sensorClosed'], 'sensor:motion': ['sensorMotion', 'sensorStill'],
  'sensor:occupancy': ['sensorOccupied', 'sensorEmpty'],
  'sensor:smoke': ['sensorSmoke', 'sensorClear'], 'sensor:gas': ['sensorGas', 'sensorClear'],
  'sensor:leak': ['sensorLeak', 'sensorDry'], 'sensor:battery_low': ['sensorBatteryLow', 'sensorBatteryOk'],
};

/** A value of a capability as its view says it ("Smoke!", "OK", "Off", "94%", a choice's own name). */
export function capabilityValueText(t: T, item: Pick<CapabilityV1, 'type' | 'options'>, value: PropertyValue | undefined,
  valueLabels?: Record<string, string>) {
  const words = SENSOR_WORDS[item.type];
  if (words && typeof value === 'boolean') return t(words[value ? 0 : 1]);
  const spec = property(item as CapabilityV1, 'value');
  const titles = item.options?.titles as Record<string, string> | undefined;
  return spec ? formatValue(spec, value, t, label => titles?.[label] ?? valueLabels?.[label] ?? humanize(label)) : String(value);
}

const ALARM_SENSORS = new Set(['sensor:smoke', 'sensor:gas', 'sensor:leak', 'sensor:battery_low']);

/** How a value reads at a glance: an alarm (smoke, a leak), a warning (a tamper alarm, a fault), all well, or a plain
 * reading (a level, a temperature). */
export function valueTone(type: string, value: unknown): 'error' | 'warning' | 'success' | 'neutral' {
  if (type === 'sensor:battery_low' && typeof value === 'boolean') return value ? 'warning' : 'neutral';
  if (ALARM_SENSORS.has(type) && typeof value === 'boolean') return value ? 'error' : 'success';
  if (type === 'enum' && typeof value === 'string' && /fault|error|fail/.test(value) && !/^no_/.test(value)) return 'warning';
  if (type === 'sensor:battery' && typeof value === 'number' && value <= 20) return 'warning';
  return 'neutral';
}

/** A capability only read (a sensor, a meter, a diagnostic): nothing to set, no button. */
export function readOnlyItem(item: CapabilityV1) {
  if (['camera', 'ptz', 'event', 'vacuum', 'media', 'cover', 'light', 'climate'].includes(baseType(item.type))) return false;
  return properties(item).every(spec => !writable(spec)) && actions(item).length === 0 && properties(item).length > 0;
}

/** A read-only capability as readings ([name, value in words, its tone]): a meter gives one per value it has. */
export function itemReadings(t: T, item: CapabilityV1, valueLabels?: Record<string, string>, rechargeable = false) {
  const own = typeof item.options?.label === 'string' ? item.options.label : null;
  const specs = properties(item).filter(spec => item.state[spec.name] !== undefined);
  if (specs.length === 1 && specs[0].name === 'value') {
    const spec = property(item, 'value');
    // A level in % (a battery, a filter's life): its bar too.
    const progress = (spec?.unit ?? item.options?.unit) === '%' && typeof item.state.value === 'number' ? item.state.value : undefined;
    return [{ key: 'value', label: own ?? capabilityLabel(t, item.type, rechargeable),
      value: capabilityValueText(t, item, item.state.value, valueLabels), tone: valueTone(item.type, item.state.value), progress }];
  }
  return specs.filter(spec => item.state[spec.name] !== null).map(spec => ({ key: spec.name,
    label: specs.length === 1 && own ? own : propertyLabel(t, spec.name),
    value: formatValue(spec, item.state[spec.name], t, label => valueLabels?.[label] ?? humanize(label)), tone: 'neutral' as const,
    progress: undefined as number | undefined }));
}

function SensorView(view: CapabilityViewProps) {
  const t = useMessages(capabilityMessages);
  const spec = property(view.item, 'value');
  if (!spec) return null;
  const words = SENSOR_WORDS[view.item.type];
  const value = view.item.state.value;
  const text = words && typeof value === 'boolean' ? t(words[value ? 0 : 1]) : formatValue(spec, value, t);
  const label = capabilityLabel(t, view.item.type, view.rechargeable);
  // A battery's or a signal's reading beside the main one (a diagnostic): one quiet line, its name and its value.
  if ((view.item.category ?? 'main') !== 'main' && view.size !== 'small') {
    return (
      <Stack direction="row" justifyContent="space-between" gap={2}>
        <Typography variant="body2" color="text.secondary">{label}</Typography>
        <Typography variant="body2" sx={{ fontVariantNumeric: 'tabular-nums' }}>{text}</Typography>
      </Stack>
    );
  }
  return (
    <Stack>
      {/* The full view names it above already (its kind, as an overline). */}
      {view.size !== 'small' && view.size !== 'full' && <Typography variant="body2" color="text.secondary">{label}</Typography>}
      <Typography variant={view.size === 'small' ? 'body1' : 'h5'} sx={{ fontVariantNumeric: 'tabular-nums' }}>{text}</Typography>
    </Stack>
  );
}

// ---- cover ------------------------------------------------------------------------------------------------

/** A cover (shutter, blind, curtain, garage): up / stop / down as round icons, its position and its slats. */
function CoverView(view: CapabilityViewProps) {
  const t = useMessages(capabilityMessages);
  const { item, size, disabled } = view;
  const state = item.state;
  const moving = state.state === 'opening' || state.state === 'closing';
  const buttons = (
    <Stack direction="row" gap={size === 'small' ? 0.25 : 0.5} justifyContent={size === 'small' ? 'flex-end' : 'flex-start'}>
      {([['open', <ArrowUpward key="u" />, state.state === 'opening'], ['stop', <Stop key="s" />, false],
         ['close', <ArrowDownward key="d" />, state.state === 'closing']] as const).map(([action, icon, active]) => (
        <RoundChoice key={action} choice={{ value: action, icon, label: t(`action.${action}` as CapabilityMessageKey) }}
          selected={active} disabled={disabled === true || (action === 'stop' && !moving && size !== 'full')}
          caption={size === 'full'} size={size === 'small' ? 30 : 40} onClick={() => view.onAction(action, {})} />
      ))}
    </Stack>
  );
  if (size === 'small') return buttons;
  if (size === 'medium') {  // the tile: the buttons and where it is, in words
    const position = property(item, 'position');
    return (
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1}>
        {buttons}
        {position && state.position !== null && state.position !== undefined && (
          <Typography variant="h6" component="p" sx={{ fontVariantNumeric: 'tabular-nums' }}>{formatValue(position, state.position, t)}</Typography>
        )}
      </Stack>
    );
  }
  return (
    <Stack gap={1}>
      {buttons}
      {state.position !== null && state.position !== undefined && <Prop view={view} name="position" t={t} />}
      {state.tilt !== null && state.tilt !== undefined && <Prop view={view} name="tilt" t={t} />}
    </Stack>
  );
}

// ---- robot vacuum ---------------------------------------------------------------------------------------------

/** A robot vacuum: what it does in words, and round buttons – start (or pause while it cleans), stop, to the dock,
 * spot clean; the full view adds locate, the suction and the mode. Only what its model supports is offered. */
function VacuumView(view: CapabilityViewProps) {
  const t = useMessages(capabilityMessages);
  const { item, size, disabled } = view;
  const activity = typeof item.state.activity === 'string' ? item.state.activity : 'unknown';
  const supported = Array.isArray(item.options?.supported) ? item.options.supported as string[] : null;
  const can = (action: string) => supported === null || supported.includes(action);
  const cleaning = activity === 'cleaning';
  const all: { action: string; icon: JSX.Element; label: string }[] = [
    cleaning ? { action: 'pause', icon: <Pause />, label: t('action.pause') }
      : { action: 'start', icon: <PlayArrow />, label: activity === 'paused' ? t('action.resume') : t('action.start') },
    { action: 'stop', icon: <Stop />, label: t('action.stop') },
    { action: 'return_home', icon: <Home />, label: t('action.return_home') },
    { action: 'clean_spot', icon: <CenterFocusStrong />, label: t('action.clean_spot') },
    { action: 'locate', icon: <NotificationsActive />, label: t('action.locate') },
  ];
  const buttons = all.filter(entry => can(entry.action) && (entry.action !== 'locate' || size === 'full'));
  const shown = size === 'small' ? buttons.slice(0, 2) : buttons;
  const word = t(`vacuum.${activity}` as CapabilityMessageKey);
  // What local control cannot do with this model (its map and rooms are in the maker's cloud): the driver's note.
  const note = size === 'full' && typeof item.options?.note === 'string' ? item.options.note : null;
  if (size === 'full') {
    return (
      <Stack gap={2.5} data-activity={activity}>
        <Typography variant="h4" component="p" sx={{ fontSize: { xs: '1.6rem', sm: '2rem' } }}
          color={activity === 'error' ? 'error.main' : 'text.primary'}>
          {word}{activity === 'error' && typeof item.state.error === 'string'
            ? ` · ${item.state.error.split(', ').map(part => view.valueLabels?.[part] ?? humanize(part)).join(', ')}` : ''}
        </Typography>
        <Stack direction="row" gap={1} flexWrap="wrap" useFlexGap>
          {shown.map(({ action, icon, label }, index) => {
            const lit = (action === 'return_home' && activity === 'returning') || (action === 'pause' && cleaning);
            return (
              <Button key={action} startIcon={icon} aria-label={label} aria-pressed={lit} size="large"
                variant={index === 0 ? 'contained' : 'text'}
                disabled={disabled === true || (action === 'stop' && ['idle', 'docked'].includes(activity))}
                onClick={() => view.onAction(action, {})}
                sx={index === 0 ? { px: 2.5 } : theme => ({ px: 2, color: 'text.primary', bgcolor: lit ? tint(theme, 'primary', 0.2) : ink(theme, 0.06),
                  '&:hover': { bgcolor: ink(theme, 0.1) } })}>
                {label}
              </Button>
            );
          })}
        </Stack>
        {(item.state.fan_speed !== undefined || item.state.mode !== undefined) && (
          <Stack gap={1.5}>
            {item.state.fan_speed !== undefined && <Prop view={view} name="fan_speed" t={t} />}
            {item.state.mode !== undefined && <Prop view={view} name="mode" t={t} />}
          </Stack>
        )}
        {note && <Alert severity="info" data-testid="vacuum-note">{note}</Alert>}
      </Stack>
    );
  }
  return (
    <Stack gap={1} data-activity={activity}>
      {note && <Alert severity="info" data-testid="vacuum-note" sx={{ mb: 1 }}>{note}</Alert>}
      <Typography variant="body1" component="p" fontWeight={600}
        color={activity === 'error' ? 'error.main' : 'text.primary'}>
        {word}{activity === 'error' && typeof item.state.error === 'string'
          // The device's own fault names, each in the UI's language (the driver's "values").
          ? ` · ${item.state.error.split(', ').map(part => view.valueLabels?.[part] ?? humanize(part)).join(', ')}` : ''}
      </Typography>
      <Stack direction="row" gap={size === 'small' ? 0.25 : 0.5} flexWrap="wrap">
        {shown.map(({ action, icon, label }) => (
          <RoundChoice key={action} choice={{ value: action, icon, label }} caption={false}
            selected={(action === 'return_home' && activity === 'returning') || (action === 'pause' && cleaning)}
            disabled={disabled === true || (action === 'stop' && ['idle', 'docked'].includes(activity))}
            size={size === 'small' ? 30 : 40} onClick={() => view.onAction(action, {})} />
        ))}
      </Stack>
    </Stack>
  );
}

/** A robot vacuum's tile (small, medium, large): its state small and its battery as an icon on one line, the
 * buttons under them; a large tile also its channel's other main choices (the work mode, the water level) and the
 * suction, as many as fit. The full view has every capability (DeviceCapabilityView). */
export function VacuumTile({ vacuum, battery, choices, extras = [], size, disabled, valueLabels, onSet, onAction }: {
  vacuum: CapabilityV1; battery?: CapabilityV1; choices: CapabilityV1[]; extras?: CapabilityV1[]; size: 'small' | 'medium' | 'large';
  disabled?: boolean; valueLabels?: Record<string, string>;
  onSet: (item: CapabilityV1, values: Record<string, PropertyValue>) => void;
  onAction: (item: CapabilityV1, action: string) => void;
}) {
  const t = useMessages(capabilityMessages);
  const state = vacuum.state;
  const activity = typeof state.activity === 'string' ? state.activity : 'unknown';
  const supported = Array.isArray(vacuum.options?.supported) ? vacuum.options.supported as string[] : null;
  const can = (action: string) => supported === null || supported.includes(action);
  const cleaning = activity === 'cleaning';
  const level = typeof battery?.state.value === 'number' ? battery.state.value : null;
  const charging = activity === 'docked';
  const BatteryIcon = charging ? BatteryChargingFull : level === null || level > 85 ? BatteryFull
    : level > 60 ? Battery80 : level > 30 ? Battery50 : Battery20;
  const all = [
    cleaning ? { action: 'pause', icon: <Pause />, label: t('action.pause') }
      : { action: 'start', icon: <PlayArrow />, label: activity === 'paused' ? t('action.resume') : t('action.start') },
    { action: 'stop', icon: <Stop />, label: t('action.stop') },
    { action: 'return_home', icon: <Home />, label: t('action.return_home') },
    { action: 'locate', icon: <NotificationsActive />, label: t('action.locate') },
  ].filter(entry => can(entry.action));
  const buttons = size === 'small' ? all.filter(entry => entry.action !== 'stop' && entry.action !== 'locate') : all;
  const word = t(`vacuum.${activity}` as CapabilityMessageKey) + (activity === 'error' && typeof state.error === 'string'
    ? ` · ${state.error.split(', ').map(part => valueLabels?.[part] ?? humanize(part)).join(', ')}` : '');
  const fanSpeed = property(vacuum, 'fan_speed');
  const valueLabel = (value: string) => valueLabels?.[value] ?? humanize(value);
  const batteryShown = level !== null && (
    <Stack direction="row" alignItems="center" gap={0.25} aria-label={t('battery', { n: level })} role="img" title={word}>
      <BatteryIcon fontSize="small" color={level <= 20 && !charging ? 'error' : 'action'} sx={{ transform: 'rotate(90deg)' }} />
      <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>{level}%</Typography>
    </Stack>
  );
  const buttonRow = (
    <Stack direction="row" gap={size === 'small' ? 0.5 : 0.75}>
      {buttons.map(({ action, icon, label }) => (
        <RoundChoice key={action} choice={{ value: action, icon, label }} caption={false}
          selected={(action === 'return_home' && activity === 'returning') || (action === 'pause' && cleaning)}
          disabled={disabled === true || (action === 'stop' && ['idle', 'docked'].includes(activity))}
          size={size === 'small' ? 30 : 36} onClick={() => onAction(vacuum, action)} />
      ))}
    </Stack>
  );
  if (size === 'small') {
    // One row: the two buttons and the battery (the state: the tile's icon and the button lit; a fault: a red sign).
    return (
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={0.5} data-activity={activity}
        data-testid="vacuum-tile">
        {buttonRow}
        {activity === 'error' ? <ErrorOutline color="error" fontSize="small" titleAccess={word} /> : batteryShown}
      </Stack>
    );
  }
  return (
    <Stack gap={size === 'large' ? 1.5 : 1} data-activity={activity} data-testid="vacuum-tile">
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1}>
        <Typography variant="body2" color={activity === 'error' ? 'error.main' : 'text.secondary'} noWrap>{word}</Typography>
        {batteryShown}
      </Stack>
      {buttonRow}
      {size === 'large' && (
        // The work mode, the water level, the suction: one row of compact lists (as many as fit: three).
        <Stack direction="row" gap={1} sx={{ pt: 0.5 }}>
          {[...choices.slice(0, 2).map(item => ({ item, spec: property(item, 'value'), name: 'value',
              label: String(item.options?.label ?? '') })),
            ...(fanSpeed && state.fan_speed !== undefined ? [{ item: vacuum, spec: fanSpeed, name: 'fan_speed', label: t('prop.fan_speed') }] : []),
          ].slice(0, 3).map(({ item, spec, name, label }) => spec && spec.values && (
            <TextField key={`${item.type}#${item.instance ?? 1}/${name}`} select size="small" fullWidth label={label}
              value={typeof item.state[name] === 'string' ? item.state[name] : ''} disabled={disabled || !writable(spec)}
              onChange={event => onSet(item, { [name]: event.target.value })}
              SelectProps={{ sx: { fontSize: 14 } }} InputLabelProps={{ shrink: true }}>
              {spec.values.map(value => <MenuItem key={value} value={value}>{valueLabel(value)}</MenuItem>)}
            </TextField>
          ))}
        </Stack>
      )}
      {size === 'large' && extras.filter(item => item.type === 'number' && writable(property(item, 'value')!)).slice(0, 1).map(item => (
        // A setting the model puts on the tile (the volume).
        <PropertyControl key={`${item.type}#${item.instance ?? 1}`} spec={property(item, 'value')!} value={item.state.value}
          label={String(item.options?.label ?? '')} disabled={disabled} onSet={values => onSet(item, values)} />
      ))}
      {size === 'large' && (() => {
        // What the model puts on the tile to read, short: the last cleaning's values on one line, and of the
        // consumables (their % left) only the one that needs changing first.
        const read = extras.filter(item => !writable(property(item, 'value')!) && typeof item.state.value === 'number');
        const parts = read.filter(item => item.options?.unit === '%');
        const last = read.filter(item => item.options?.unit !== '%');
        const worst = parts.reduce<CapabilityV1 | null>((low, item) => !low || (item.state.value as number) < (low.state.value as number) ? item : low, null);
        return read.length > 0 && (
          <Stack gap={0} data-testid="vacuum-readings">
            {last.length > 0 && (
              <Typography variant="caption" color="text.secondary" noWrap>
                {t('lastCleaning')}: {last.map(item => formatValue(property(item, 'value')!, item.state.value, t)).join(' · ')}
              </Typography>
            )}
            {worst && (
              <Typography variant="caption" color={(worst.state.value as number) <= 10 ? 'warning.main' : 'text.secondary'} noWrap>
                {t('consumables')}: {worst.state.value as number}% ({String(worst.options?.label ?? '')})
              </Typography>
            )}
          </Stack>
        );
      })()}
    </Stack>
  );
}

// ---- event (a button's presses) ----------------------------------------------------------------------------

/** A button: its last press in words and when, and how many since the controller started (a tile: the last one). */
function EventView(view: CapabilityViewProps) {
  const t = useMessages(capabilityMessages);
  const { item, size } = view;
  const last = typeof item.state.event === 'string' ? item.state.event : null;
  const at = typeof item.state.at === 'number' && item.state.at > 1e9
    ? new Date(item.state.at * 1000).toLocaleTimeString(uiLocale(), { hour: '2-digit', minute: '2-digit' }) : null;
  // A camera's events have their own names (camera event registry); a button's presses are the driver's words.
  const camera = Array.isArray(item.options?.events) && (item.options!.events as string[]).includes('motion');
  const word = last ? (view.valueLabels?.[last] ?? eventName(t, last)) : t(camera ? 'noEvent' : 'noPress');
  // Several buttons on one channel (a Hue dimmer switch): each says which it is ("Button 2", already translated).
  const own = typeof item.options?.label === 'string' ? item.options.label : null;
  return (
    <Stack gap={0.25}>
      {own && <Typography variant="caption" color="text.secondary">{own}</Typography>}
      <Typography variant={size === 'full' ? 'h6' : 'body2'} fontWeight={600}>{word}{at ? ` · ${at}` : ''}</Typography>
      {size === 'full' && typeof item.state.count === 'number' && (
        <Typography variant="caption" color="text.secondary">{t(camera ? 'eventCount' : 'pressCount', { n: item.state.count })}</Typography>
      )}
    </Stack>
  );
}

// ---- everything else: every property and action, straight from the catalogue -------------------------------

function GenericView(view: CapabilityViewProps) {
  const t = useMessages(capabilityMessages);
  // A button that cannot be undone (a consumable's reset) asks first (the driver's "confirm").
  const [asking, setAsking] = useState<string | null>(null);
  const ownLabel = typeof view.item.options?.label === 'string' ? view.item.options.label : '';
  // A button's "available" is not a row of its own: it only greys the button (a card's format with no card).
  const specs = view.item.type === 'button' ? [] : properties(view.item);
  const shown = view.size === 'small' ? specs.slice(0, 1) : specs;
  const buttons = actions(view.item).filter(action => action.args.length === 0);
  const unavailable = view.item.type === 'button' && view.item.state.available === false;
  // A list's own names of its values (a Hue room's scenes), already in the UI's language (translateDevices).
  const titles = view.item.options?.titles as Record<string, string> | undefined;
  return (
    <Stack gap={1}>
      {shown.map(spec => (
        <PropertyControl key={spec.name} spec={spec} value={view.item.state[spec.name]}
          label={baseType(view.item.type) === view.item.type && ['binary', 'number', 'enum', 'text'].includes(view.item.type)
            ? String(view.item.options?.label ?? propertyLabel(t, spec.name)) : propertyLabel(t, spec.name)}
          valueLabel={value => titles?.[value] ?? view.valueLabels?.[value] ?? humanize(value)} assumed={view.item.assumed} disabled={view.disabled || !writable(spec)}
          onSet={view.onSet} onLive={view.onLive} />
      ))}
      {view.size !== 'small' && buttons.length > 0 && (
        <Box>
          <Stack direction="row" gap={1} flexWrap="wrap" useFlexGap>
            {buttons.map(action => {
              const key = `action.${action.name}` as CapabilityMessageKey;
              // A generic button says what it does in the driver's own words ("Reset filter"), not just "Press".
              const own = view.item.type === 'button' && typeof view.item.options?.label === 'string' ? view.item.options.label : null;
              const text = own ?? (key in capabilityMessages.hu ? t(key) : humanize(action.name));
              return (
                <Button key={action.name} size={view.size === 'full' ? 'medium' : 'small'} variant={view.size === 'full' ? 'text' : 'outlined'}
                  disabled={view.disabled || unavailable}
                  sx={view.size === 'full' ? theme => ({ bgcolor: tint(theme, 'primary', 0.1), '&:hover': { bgcolor: tint(theme, 'primary', 0.18) } }) : undefined}
                  onClick={() => view.item.options?.confirm === true ? setAsking(action.name) : view.onAction(action.name, {})}>
                  {text}
                </Button>
              );
            })}
          </Stack>
        </Box>
      )}
      <Dialog open={asking !== null} onClose={() => setAsking(null)}>
        <DialogTitle>{ownLabel || humanize(asking ?? '')}</DialogTitle>
        <DialogContent><Typography>{t('confirmText')}</Typography></DialogContent>
        <DialogActions>
          <Button onClick={() => setAsking(null)}>{t('confirmNo')}</Button>
          <Button variant="contained" onClick={() => { const action = asking; setAsking(null); if (action) view.onAction(action, {}); }}>
            {t('confirmYes')}
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}

/** A thermostat on a channel (a Shelly Wall Display, a BLU TRV): its mode, its target and the room's temperature –
 * only what it has (an air conditioner has its own package with every function). */
function ClimateView(view: CapabilityViewProps) {
  const t = useMessages(capabilityMessages);
  const wanted = ['mode', 'target_temperature', 'current_temperature'];
  const specs = properties(view.item).filter(spec => wanted.includes(spec.name)
    && (spec.name !== 'mode' || (spec.values?.length ?? 0) > 1));
  const shown = view.size === 'small' ? specs.filter(spec => spec.name === 'target_temperature') : specs;
  return (
    <Stack gap={1}>
      {shown.map(spec => (
        <PropertyControl key={spec.name} spec={spec} value={view.item.state[spec.name]} label={propertyLabel(t, spec.name)}
          valueLabel={value => view.valueLabels?.[value] ?? humanize(value)} assumed={view.item.assumed}
          disabled={view.disabled || !writable(spec)} onSet={view.onSet} onLive={view.onLive} />
      ))}
    </Stack>
  );
}

/** The view of each catalogue capability; anything else falls back to the generic one. */
export const CAPABILITY_VIEWS: Record<string, ComponentType<CapabilityViewProps>> = {
  switch: SwitchView,
  light: LightView,
  media: MediaView,
  power_meter: PowerMeterView,
  sensor: SensorView,
  cover: CoverView,
  event: EventView,
  climate: ClimateView,
  vacuum: VacuumView,
  camera: CameraView,
  ptz: PtzView,
};

export function CapabilityView(props: CapabilityViewProps) {
  const View = CAPABILITY_VIEWS[baseType(props.item.type)] ?? GenericView;
  return <View {...props} />;
}

export { GenericView };
