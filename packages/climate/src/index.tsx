/**
 * Air conditioners and other climate devices (the `climate` capability, e.g. a Gree unit): the room temperature,
 * on/off, the mode, the target temperature, the fan, the louvres, the presets and the switches. Every choice is a row
 * of round icon buttons (no drop-down lists). What the user asked shows at once (optimistically) and the device's
 * answer replaces it.
 *
 * Sizes: small (1×1) – the room temperature, the mode and the power button; medium (2×1) – also the target with − / +;
 * large (2×2) – also the modes and the fan; full – also the louvres (vertical, horizontal), the presets and the
 * switches the unit has: every property of the capability.
 *
 * `ClimatePicker` is the same choices for an automation: each may be left unchanged (nothing selected).
 */
import AcUnit from '@mui/icons-material/AcUnit';
import Add from '@mui/icons-material/Add';
import Air from '@mui/icons-material/Air';
import AutoMode from '@mui/icons-material/AutoMode';
import Bedtime from '@mui/icons-material/Bedtime';
import DoNotDisturbOn from '@mui/icons-material/DoNotDisturbOn';
import EnergySavingsLeaf from '@mui/icons-material/EnergySavingsLeaf';
import EmojiNature from '@mui/icons-material/EmojiNature';
import Insights from '@mui/icons-material/Insights';
import LightMode from '@mui/icons-material/LightMode';
import Park from '@mui/icons-material/Park';
import PowerSettingsNew from '@mui/icons-material/PowerSettingsNew';
import Remove from '@mui/icons-material/Remove';
import RocketLaunch from '@mui/icons-material/RocketLaunch';
import SevereCold from '@mui/icons-material/SevereCold';
import Spa from '@mui/icons-material/Spa';
import VolumeOff from '@mui/icons-material/VolumeOff';
import WaterDrop from '@mui/icons-material/WaterDrop';
import WbSunny from '@mui/icons-material/WbSunny';
import WindPower from '@mui/icons-material/WindPower';
import { alpha, Box, IconButton, Stack, SvgIcon, Typography, useTheme } from '@mui/material';
import { useEffect, useState, type ReactNode } from 'react';
import {
  capabilityRest, controlsEnabled, defineDevice, Panel, defineMessages, describeDevice, IconChoices, RoundChoice, uiLocale, useMessages,
  type CapabilityV1, type IconChoice, type Device, type DeviceCommand, type DeviceViewProps,
} from '@george-home/shared-ui';

const messages = defineMessages({
  hu: {
    kind: 'Klíma', room: 'Szoba', target: 'Beállítva', mode: 'Üzemmód', fan: 'Ventilátor', power: '{name} be/ki',
    lower: 'Hűvösebb', higher: 'Melegebb', noClimate: 'Ez az eszköz nem jelent klímát.', unknown: '–',
    swing: 'Függőleges lamella', swingHorizontal: 'Vízszintes lamella', presets: 'Program', switches: 'Funkciók',
    pickerHint: 'Amit nem jelölsz ki, az nem változik. Egy kapcsoló koppintásra: be → ki → nem változik.',
    switchOn: 'be', switchOff: 'ki', switchKeep: 'nem változik',
    mode_off: 'Kikapcsolva', mode_auto: 'Automata', mode_cool: 'Hűtés', mode_dry: 'Párátlanítás', mode_fan_only: 'Ventilátor',
    mode_heat: 'Fűtés', fan_auto: 'Automata', fan_low: '1', fan_medium_low: '2', fan_medium: '3', fan_medium_high: '4', fan_high: '5', fan_quiet: 'Csendes', fan_turbo: 'Turbó',
    hint_low: 'Halk', hint_medium: 'Közepes', hint_high: 'Erős',
    swing_default: 'Alapállás', swing_full_swing: 'Teljes lengés', swing_fixed_upper: 'Fent', swing_fixed_upper_middle: 'Középen fent',
    swing_fixed_middle: 'Középen', swing_fixed_lower_middle: 'Középen lent', swing_fixed_lower: 'Lent',
    swing_swing_upper: 'Lengés fent', swing_swing_upper_middle: 'Lengés középen fent', swing_swing_middle: 'Lengés középen',
    swing_swing_lower_middle: 'Lengés középen lent', swing_swing_lower: 'Lengés lent', swing_left: 'Balra',
    swing_left_center: 'Balra középen', swing_center: 'Középen', swing_right_center: 'Jobbra középen', swing_right: 'Jobbra',
    preset_none: 'Nincs program', preset_eco: 'Eco', preset_away: 'Fagyvédelem 8 °C', preset_boost: 'Turbó', preset_sleep: 'Alvás', preset_comfort: 'Komfort', preset_ieco: 'iECO',
    switch_display_light: 'Kijelző', switch_quiet: 'Csendes', switch_fresh_air: 'Friss levegő', switch_xfan: 'X-Fan',
    switch_ionizer: 'Ionizáló',
    hint_eco: 'Takarékos üzem', hint_away: 'Távollétben 8 °C-on tartja (fagyvédelem)', hint_boost: 'Teljes erővel, gyorsan',
    hint_sleep: 'Éjszakára lassan igazítja a hőmérsékletet', hint_xfan: 'Kikapcsolás után kiszárítja a belső egységet',
    hint_display_light: 'A beltéri egység kijelzője', hint_quiet: 'Halkabb működés', hint_fresh_air: 'Friss levegő beszívása',
    hint_ionizer: 'Ionizálás (egészség mód)', hint_comfort: 'Kellemes hőérzetre igazítja a működést',
    hint_ieco: 'Okos takarékos üzem: a kompresszort a terheléshez igazítja',
  },
  en: {
    kind: 'Air conditioner', room: 'Room', target: 'Set to', mode: 'Mode', fan: 'Fan', power: '{name} on/off',
    lower: 'Cooler', higher: 'Warmer', noClimate: 'This device reports no climate.', unknown: '–',
    swing: 'Vertical louvres', swingHorizontal: 'Horizontal louvres', presets: 'Programme', switches: 'Features',
    pickerHint: 'What you leave unselected stays as it is. A switch goes on → off → unchanged with each tap.',
    switchOn: 'on', switchOff: 'off', switchKeep: 'unchanged',
    mode_off: 'Off', mode_auto: 'Auto', mode_cool: 'Cool', mode_dry: 'Dry', mode_fan_only: 'Fan only', mode_heat: 'Heat',
    fan_auto: 'Auto', fan_low: '1', fan_medium_low: '2', fan_medium: '3', fan_medium_high: '4', fan_high: '5', fan_quiet: 'Quiet', fan_turbo: 'Turbo',
    hint_low: 'Low', hint_medium: 'Medium', hint_high: 'High',
    swing_default: 'Default', swing_full_swing: 'Full swing', swing_fixed_upper: 'Top', swing_fixed_upper_middle: 'Upper middle',
    swing_fixed_middle: 'Middle', swing_fixed_lower_middle: 'Lower middle', swing_fixed_lower: 'Bottom',
    swing_swing_upper: 'Swing top', swing_swing_upper_middle: 'Swing upper middle', swing_swing_middle: 'Swing middle',
    swing_swing_lower_middle: 'Swing lower middle', swing_swing_lower: 'Swing bottom', swing_left: 'Left',
    swing_left_center: 'Left centre', swing_center: 'Centre', swing_right_center: 'Right centre', swing_right: 'Right',
    preset_none: 'No programme', preset_eco: 'Eco', preset_away: 'Frost guard 8 °C', preset_boost: 'Turbo', preset_sleep: 'Sleep', preset_comfort: 'Comfort', preset_ieco: 'iECO',
    switch_display_light: 'Display', switch_quiet: 'Quiet', switch_fresh_air: 'Fresh air', switch_xfan: 'X-Fan',
    switch_ionizer: 'Ioniser',
    hint_eco: 'Energy saving', hint_away: 'Keeps 8 °C while you are away (frost guard)', hint_boost: 'Full power, fast',
    hint_sleep: 'Eases the temperature for the night', hint_xfan: 'Dries the indoor unit after it is switched off',
    hint_display_light: 'The indoor unit’s display', hint_quiet: 'Quieter running', hint_fresh_air: 'Takes in fresh air',
    hint_ionizer: 'Ionising (health mode)', hint_comfort: 'Runs for a pleasant feel',
    hint_ieco: 'Smart energy saving: the compressor follows the load',
  },
});
type Key = keyof typeof messages.hu;
type T = (key: Key, values?: Record<string, string | number>) => string;

const has = (key: string): key is Key => key in messages.hu;
const say = (t: T, key: string, fallback: string) => (has(key) ? t(key) : fallback);

export type ClimateOptions = {
  modes?: string[]; fan_modes?: string[]; min?: number; max?: number; step?: number;
  swing_modes?: string[]; swing_horizontal_modes?: string[]; preset_modes?: string[];
};
export const CLIMATE_SWITCHES = ['display_light', 'quiet', 'fresh_air', 'xfan', 'ionizer'] as const;
type Values = Record<string, unknown>;

// ---- icons -----------------------------------------------------------------------------------------------------

const MODE_ICONS: Record<string, ReactNode> = {
  auto: <AutoMode />, cool: <AcUnit />, dry: <WaterDrop />, fan_only: <Air />, heat: <WbSunny />,
};
const MODE_COLORS: Record<string, string> = { cool: '#1e88e5', heat: '#ef6c00', dry: '#00897b', fan_only: '#5e6ad2', auto: '#6d4c41' };
const PRESET_ICONS: Record<string, ReactNode> = {
  none: <DoNotDisturbOn />, eco: <EnergySavingsLeaf />, away: <SevereCold />, boost: <RocketLaunch />, sleep: <Bedtime />,
  comfort: <EmojiNature />, ieco: <Insights />,
};
const SWITCH_ICONS: Record<string, ReactNode> = {
  display_light: <LightMode />, quiet: <VolumeOff />, fresh_air: <Park />, xfan: <WindPower />, ionizer: <Spa />,
};

/** The fan's speed as rising bars. */
function FanIcon({ level }: { level: number }) {
  return (
    <SvgIcon viewBox="0 0 24 24">
      {[1, 2, 3, 4, 5].map(bar => (
        <rect key={bar} x={2 + (bar - 1) * 4.2} y={20 - bar * 3.2} width={3} height={bar * 3.2 + 1} rx={1}
          opacity={bar <= level ? 1 : 0.25} />
      ))}
    </SvgIcon>
  );
}

// Where the louvres point: degrees below the horizontal (vertical louvres), degrees from straight ahead (horizontal).
const VERTICAL_ANGLES: Record<string, number | [number, number]> = {
  fixed_upper: 8, fixed_upper_middle: 24, fixed_middle: 40, fixed_lower_middle: 56, fixed_lower: 72,
  swing_upper: [4, 28], swing_upper_middle: [18, 44], swing_middle: [32, 58], swing_lower_middle: [46, 72], swing_lower: [60, 86],
  full_swing: [4, 86],
};
const HORIZONTAL_ANGLES: Record<string, number | [number, number]> = {
  left: -60, left_center: -30, center: 0, right_center: 30, right: 60, full_swing: [-70, 70],
};

/** A louvre position drawn: the unit's outlet and the air going out at that angle (an arc between two ends when it
 * swings). The unit's own default: the "auto" icon. */
function LouvreIcon({ position, horizontal }: { position: string; horizontal: boolean }) {
  const angle = (horizontal ? HORIZONTAL_ANGLES : VERTICAL_ANGLES)[position];
  if (angle === undefined) return <AutoMode />;
  // Vertical: from the outlet at the top left, rightwards and down. Horizontal: from the outlet at the bottom, upwards.
  const origin = horizontal ? [12, 21] : [4, 5];
  const point = (degrees: number, length: number) => {
    const radians = (degrees * Math.PI) / 180;
    const [x, y] = horizontal
      ? [origin[0] + length * Math.sin(radians), origin[1] - length * Math.cos(radians)]
      : [origin[0] + length * Math.cos(radians), origin[1] + length * Math.sin(radians)];
    return [Number(x.toFixed(1)), Number(y.toFixed(1))];
  };
  const outlet = horizontal ? 'M5 21.5h14' : 'M3.5 2v6';
  if (typeof angle === 'number') {
    const [x, y] = point(angle, 15);
    return (
      <SvgIcon viewBox="0 0 24 24">
        <path d={outlet} stroke="currentColor" strokeWidth={2} strokeLinecap="round" fill="none" />
        <path d={`M${origin[0]} ${origin[1]}L${x} ${y}`} stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" fill="none" />
        <circle cx={x} cy={y} r={2.2} />
      </SvgIcon>
    );
  }
  // Swinging: the fan of air it sweeps, its two edges drawn.
  const [from, to] = angle;
  const [x1, y1] = point(from, 16);
  const [x2, y2] = point(to, 16);
  const wide = Math.abs(to - from) > 180 ? 1 : 0;
  return (
    <SvgIcon viewBox="0 0 24 24">
      <path d={outlet} stroke="currentColor" strokeWidth={2} strokeLinecap="round" fill="none" />
      <path d={`M${origin[0]} ${origin[1]}L${x1} ${y1}A16 16 0 ${wide} 1 ${x2} ${y2}Z`} fill="currentColor" opacity={0.35} />
      <path d={`M${x1} ${y1}L${origin[0]} ${origin[1]}L${x2} ${y2}`} stroke="currentColor" strokeWidth={1.8} strokeLinecap="round"
        strokeLinejoin="round" fill="none" />
      <path d={`M${x1} ${y1}A16 16 0 ${wide} 1 ${x2} ${y2}`} stroke="currentColor" strokeWidth={2.2} strokeLinecap="round" fill="none" />
    </SvgIcon>
  );
}

// ---- the round icon choices ------------------------------------------------------------------------------------

type Choice = IconChoice;

const modeChoices = (t: T, modes: string[]): Choice[] => modes.filter(mode => mode !== 'off').map(mode => ({
  value: mode, icon: MODE_ICONS[mode] ?? <AutoMode />, label: say(t, `mode_${mode}`, mode), color: MODE_COLORS[mode],
}));
const fanChoices = (t: T, fans: string[]): Choice[] => {
  const speeds = fans.filter(fan => fan !== 'auto');
  return fans.map(fan => ({
    value: fan, icon: fan === 'auto' ? <AutoMode /> : <FanIcon level={Math.round(((speeds.indexOf(fan) + 1) * 5) / speeds.length)} />,
    label: say(t, `fan_${fan}`, fan), hint: say(t, `hint_${fan}`, ''),
  }));
};
const louvreChoices = (t: T, positions: string[], horizontal: boolean): Choice[] => positions.map(position => ({
  value: position, icon: <LouvreIcon position={position} horizontal={horizontal} />, label: say(t, `swing_${position}`, position),
}));
const presetChoices = (t: T, presets: string[], withNone: boolean): Choice[] => presets
  .filter(preset => withNone || preset !== 'none')
  .map(preset => ({ value: preset, icon: PRESET_ICONS[preset] ?? <AutoMode />, label: say(t, `preset_${preset}`, preset),
    hint: say(t, `hint_${preset}`, '') }));
const switchChoice = (t: T, name: string): Choice => ({
  value: name, icon: SWITCH_ICONS[name] ?? <AutoMode />, label: say(t, `switch_${name}`, name), hint: say(t, `hint_${name}`, ''),
});

/** The louvres: the vertical ones in rows (default and full swing; fixed; swinging), then the horizontal ones. */
function Louvres({ state, options, enabled, set, t, optional = false }: {
  state: Values; options: ClimateOptions; enabled: boolean; set: (values: Values) => void; t: T; optional?: boolean;
}) {
  const vertical = options.swing_modes ?? [];
  const horizontal = options.swing_horizontal_modes ?? [];
  const pick = (property: string) => (value: string | null) => set({ [property]: value });
  const rows = [vertical.filter(item => !item.startsWith('fixed_') && !item.startsWith('swing_')),
    vertical.filter(item => item.startsWith('fixed_')), vertical.filter(item => item.startsWith('swing_'))].filter(row => row.length);
  return (
    <>
      {rows.length > 0 && (
        <Box component="section" aria-label={t('swing')}>
          <Typography variant="overline" color="text.secondary" component="h3" sx={{ lineHeight: 2 }}>{t('swing')}</Typography>
          <Stack gap={0.5}>
            {rows.map(row => (
              <IconChoices key={row[0]} choices={louvreChoices(t, row, false)} value={state.swing_mode} disabled={!enabled}
                onChange={pick('swing_mode')} optional={optional} size={38} />
            ))}
          </Stack>
        </Box>
      )}
      {horizontal.length > 0 && (
        <IconChoices title={t('swingHorizontal')} choices={louvreChoices(t, horizontal, true)} value={state.swing_horizontal_mode}
          disabled={!enabled} onChange={pick('swing_horizontal_mode')} optional={optional} size={38} />
      )}
    </>
  );
}

// ---- the device views ------------------------------------------------------------------------------------------

function climateOf(device: Device) {
  for (const channel of describeDevice(device).channels) {
    const item = channel.capabilities.find(capability => capability.type === 'climate');
    if (item) return { channel: channel.index, item, viewOnly: channel.access === 'view' };
  }
  return null;
}

// In the UI's own way (21,5 °C in Hungarian).
const degrees = (value: unknown, t: T) => (typeof value === 'number'
  ? `${(Math.round(value * 10) / 10).toLocaleString(uiLocale(), { maximumFractionDigits: 1 })} °C` : t('unknown'));

/** The climate capability with what was just asked on top, and a way to ask more. */
function useClimate(props: DeviceViewProps<Device>) {
  const [asked, setAsked] = useState<Values>({});
  useEffect(() => { if (!props.pending) setAsked({}); }, [props.pending]);
  const found = climateOf(props.device);
  const item = found ? ({ ...found.item, state: { ...found.item.state, ...asked } } as CapabilityV1) : null;
  const options = (found?.item.options ?? {}) as ClimateOptions;
  const set = (values: Values) => {
    if (!found) return;
    setAsked(current => ({ ...current, ...values, ...('mode' in values ? { on: values.mode !== 'off' } : {}) }));
    props.send({ action: 'capability', params: { channel: found.channel, capability: 'climate', instance: 1, set: values } } as unknown as DeviceCommand);
  };
  return { found, item, options, set, enabled: controlsEnabled(props) && !found?.viewOnly };
}

const powered = (state: Values) => state.on === true || (state.on !== false && state.mode != null && state.mode !== 'off');
const isOn = (device: Device) => powered(climateOf(device)?.item.state ?? {});

function Room({ item, t, big = false }: { item: CapabilityV1; t: T; big?: boolean }) {
  const state = item.state;
  return (
    <Box>
      <Typography variant={big ? 'h3' : 'h5'} component="p" sx={{ fontVariantNumeric: 'tabular-nums', lineHeight: 1.1, fontWeight: 600 }}>
        {degrees(state.current_temperature, t)}
      </Typography>
      <Typography variant="caption" color="text.secondary">
        {t('room')} · {say(t, `mode_${state.on === false ? 'off' : String(state.mode)}`, t('unknown'))}
      </Typography>
    </Box>
  );
}

/** The power button: round, coloured by the mode while it runs. */
function Power({ props, item, enabled, set, t, size = 44 }: {
  props: DeviceViewProps<Device>; item: CapabilityV1; enabled: boolean; set: (values: Values) => void; t: T; size?: number;
}) {
  const theme = useTheme();
  const on = powered(item.state);
  const color = MODE_COLORS[String(item.state.mode)] ?? theme.palette.primary.main;
  return (
    <IconButton aria-label={t('power', { name: props.device.name })} aria-pressed={on} disabled={!enabled || item.state.on == null}
      onClick={() => set({ on: !on })}
      sx={{ width: size, height: size, bgcolor: on ? color : alpha(theme.palette.text.primary, 0.06), color: on ? '#fff' : 'text.secondary',
        '&:hover': { bgcolor: on ? alpha(color, 0.85) : alpha(theme.palette.text.primary, 0.12) } }}>
      <PowerSettingsNew />
    </IconButton>
  );
}

function Target({ item, options, enabled, set, t, big = false }: {
  item: CapabilityV1; options: ClimateOptions; enabled: boolean; set: (values: Values) => void; t: T; big?: boolean;
}) {
  const value = item.state.target_temperature;
  const step = options.step ?? 1;
  const min = options.min ?? 16;
  const max = options.max ?? 30;
  const change = (by: number) => typeof value === 'number' && set({ target_temperature: Math.min(max, Math.max(min, value + by)) });
  const usable = enabled && typeof value === 'number' && item.state.on !== false;
  return (
    <Stack direction="row" alignItems="center" gap={big ? 1.5 : 0.5}>
      <IconButton size={big ? 'medium' : 'small'} aria-label={t('lower')} disabled={!usable || (value as number) <= min} onClick={() => change(-step)}
        sx={{ border: 1, borderColor: 'divider' }}><Remove /></IconButton>
      <Box sx={{ minWidth: big ? 88 : 64, textAlign: 'center' }}>
        <Typography variant={big ? 'h4' : 'h6'} component="p" sx={{ fontVariantNumeric: 'tabular-nums', lineHeight: 1.1 }}>{degrees(value, t)}</Typography>
        <Typography variant="caption" color="text.secondary">{t('target')}</Typography>
      </Box>
      <IconButton size={big ? 'medium' : 'small'} aria-label={t('higher')} disabled={!usable || (value as number) >= max} onClick={() => change(step)}
        sx={{ border: 1, borderColor: 'divider' }}><Add /></IconButton>
    </Stack>
  );
}

function Small(props: DeviceViewProps<Device>) {
  const t = useMessages(messages) as T;
  const { item, set, enabled } = useClimate(props);
  if (!item) return <Typography variant="body2" color="text.secondary">{t('noClimate')}</Typography>;
  return (
    <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1}>
      <Room item={item} t={t} />
      <Power props={props} item={item} enabled={enabled} set={set} t={t} size={36} />
    </Stack>
  );
}

function Medium(props: DeviceViewProps<Device>) {
  const t = useMessages(messages) as T;
  const { item, options, set, enabled } = useClimate(props);
  if (!item) return <Typography variant="body2" color="text.secondary">{t('noClimate')}</Typography>;
  return (
    <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1}>
      <Room item={item} t={t} />
      <Target item={item} options={options} enabled={enabled} set={set} t={t} />
      <Power props={props} item={item} enabled={enabled} set={set} t={t} size={36} />
    </Stack>
  );
}

/** The mode and the fan as icon rows (large widget: small, without names; full view: with names). */
function ModeAndFan({ item, options, enabled, set, t, compact = false }: {
  item: CapabilityV1; options: ClimateOptions; enabled: boolean; set: (values: Values) => void; t: T; compact?: boolean;
}) {
  const running = enabled && item.state.on !== false;
  return (
    <>
      <IconChoices title={compact ? undefined : t('mode')} choices={modeChoices(t, options.modes ?? [])}
        value={item.state.on === false ? null : item.state.mode} disabled={!enabled} onChange={mode => mode && set({ mode })}
        size={compact ? 34 : 44} caption={!compact} />
      <IconChoices title={compact ? undefined : t('fan')} choices={fanChoices(t, options.fan_modes ?? [])} value={item.state.fan_mode}
        disabled={!running} onChange={fan => fan && set({ fan_mode: fan })} size={compact ? 34 : 40} caption={!compact} />
      {compact && item.state.on !== false && (
        // The icons have no names here: what is chosen, in words, on one small line.
        <Typography variant="caption" color="text.secondary" noWrap data-testid="climate-chosen">
          {say(t, `mode_${String(item.state.mode)}`, String(item.state.mode ?? ''))}
          {item.state.fan_mode ? ` · ${t('fan')}: ${say(t, `fan_${String(item.state.fan_mode)}`, String(item.state.fan_mode))}` : ''}
        </Typography>
      )}
    </>
  );
}

function Large(props: DeviceViewProps<Device>) {
  const t = useMessages(messages) as T;
  const { item, options, set, enabled } = useClimate(props);
  if (!item) return <Typography variant="body2" color="text.secondary">{t('noClimate')}</Typography>;
  return (
    <Stack gap={1}>
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1}>
        <Room item={item} t={t} />
        <Power props={props} item={item} enabled={enabled} set={set} t={t} />
      </Stack>
      <Target item={item} options={options} enabled={enabled} set={set} t={t} />
      <ModeAndFan item={item} options={options} enabled={enabled} set={set} t={t} compact />
    </Stack>
  );
}

/** The presets (one at a time; the chosen one again: none) and the switches the unit has. */
function PresetsAndSwitches({ state, options, enabled, set, t }: {
  state: Values; options: ClimateOptions; enabled: boolean; set: (values: Values) => void; t: T;
}) {
  const switches = CLIMATE_SWITCHES.filter(name => state[name] !== null && state[name] !== undefined);
  return (
    <>
      {state.preset_mode != null && (
        <IconChoices title={t('presets')} choices={presetChoices(t, options.preset_modes ?? [], false)} value={state.preset_mode}
          disabled={!enabled} optional onChange={preset => set({ preset_mode: preset ?? 'none' })} />
      )}
      {switches.length > 0 && (
        <Box component="section" aria-label={t('switches')}>
          <Typography variant="overline" color="text.secondary" component="h3" sx={{ lineHeight: 2 }}>{t('switches')}</Typography>
          <Stack direction="row" gap={0.5} flexWrap="wrap" useFlexGap>
            {switches.map(name => (
              <RoundChoice key={name} choice={switchChoice(t, name)} selected={state[name] === true} disabled={!enabled}
                onClick={() => set({ [name]: state[name] !== true })} />
            ))}
          </Stack>
        </Box>
      )}
    </>
  );
}

// The unit's other capabilities (settings, readings, buttons: a Midea's breeze modes, filter, energy), as everywhere.
const Rest = capabilityRest(['climate']);

function Full(props: DeviceViewProps<Device>) {
  return (
    <Stack gap={2.5}>
      <Panel><ClimatePanel {...props} /></Panel>
      <Rest {...props} />
    </Stack>
  );
}
// It lays itself out on panels: its own climate panel, then the rest.
(Full as { panels?: boolean }).panels = true;

function ClimatePanel(props: DeviceViewProps<Device>) {
  const t = useMessages(messages) as T;
  const { item, options, set, enabled } = useClimate(props);
  if (!item) return <Typography variant="body2" color="text.secondary">{t('noClimate')}</Typography>;
  const running = enabled && item.state.on !== false;
  return (
    <Stack gap={2}>
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={2} flexWrap="wrap">
        <Room item={item} t={t} big />
        <Target item={item} options={options} enabled={enabled} set={set} t={t} big />
        <Power props={props} item={item} enabled={enabled} set={set} t={t} size={56} />
      </Stack>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, columnGap: 4, rowGap: 2, alignItems: 'start' }}>
        <Stack gap={2}>
          <ModeAndFan item={item} options={options} enabled={enabled} set={set} t={t} />
          <PresetsAndSwitches state={item.state} options={options} enabled={running} set={set} t={t} />
        </Stack>
        <Stack gap={2}>
          <Louvres state={item.state} options={options} enabled={running} set={set} t={t} />
        </Stack>
      </Box>
    </Stack>
  );  // every property of the climate capability is here, in the user's words
}

// ---- automations -----------------------------------------------------------------------------------------------

/** An automation's wanted settings of an air conditioner that is to be on: every choice optional (nothing chosen:
 * unchanged); a switch goes on → off → unchanged. `choices`: the unit's own lists and the switches it has. */
export function ClimatePicker({ choices, value, onChange }: {
  choices: ClimateOptions & { switches?: string[] }; value: Values; onChange: (next: Values) => void;
}) {
  const t = useMessages(messages) as T;
  const set = (values: Values) => {
    const next = { ...value };
    for (const [key, item] of Object.entries(values)) {
      if (item === null || item === undefined) delete next[key]; else next[key] = item;
    }
    onChange(next);
  };
  const switches = choices.switches ?? [];
  return (
    <Stack gap={0.5}>
      <Typography variant="caption" color="text.secondary">{t('pickerHint')}</Typography>
      <IconChoices title={t('mode')} choices={modeChoices(t, choices.modes?.length ? choices.modes : ['auto', 'cool', 'dry', 'fan_only', 'heat'])}
        value={value.mode} disabled={false} optional onChange={mode => set({ mode })} size={38} />
      <IconChoices title={t('fan')} choices={fanChoices(t, choices.fan_modes ?? [])} value={value.fan_mode} disabled={false}
        optional onChange={fan => set({ fan_mode: fan })} size={36} />
      <Louvres state={value} options={choices} enabled set={set} t={t} optional />
      <IconChoices title={t('presets')} choices={presetChoices(t, choices.preset_modes ?? [], true)} value={value.preset_mode}
        disabled={false} optional onChange={preset => set({ preset_mode: preset })} size={38} />
      {switches.length > 0 && (
        <Box component="section" aria-label={t('switches')}>
          <Typography variant="overline" color="text.secondary" component="h3" sx={{ lineHeight: 2 }}>{t('switches')}</Typography>
          <Stack direction="row" gap={0.5} flexWrap="wrap" useFlexGap>
            {switches.map(name => {
              const current = value[name];
              const choice = switchChoice(t, name);
              const word = current === true ? t('switchOn') : current === false ? t('switchOff') : t('switchKeep');
              return (
                <RoundChoice key={name} size={38} disabled={false} selected={current === true} crossed={current === false}
                  choice={{ ...choice, label: `${choice.label}: ${word}` }}
                  onClick={() => set({ [name]: current === undefined ? true : current === true ? false : null })} />
              );
            })}
          </Stack>
        </Box>
      )}
    </Stack>
  );
}

export const climateDefinition = defineDevice<Device>({
  kindLabel: { hu: messages.hu.kind, en: messages.en.kind },
  icon: (device, online) => <AcUnit color={online && isOn(device) ? 'info' : 'disabled'} />,
  isActive: isOn,
  defaultSize: 'medium',
  widgets: { small: Small, medium: Medium, large: Large },
  FullView: Full,
  analytics: {
    stats: [
      { key: 'on_seconds_total', label: { hu: 'Bekapcsolt idő', en: 'Time on' }, unit: 'duration' },
      { key: 'switch_ons', label: { hu: 'Bekapcsolások', en: 'Times switched on' }, unit: 'count' },
      { key: 'availability_pct', label: { hu: 'Elérhetőség', en: 'Availability' }, unit: 'percent' },
    ],
    charts: [
      { key: 'on_seconds', label: { hu: 'Bekapcsolt idő', en: 'Time on' }, type: 'bar', unit: 'duration', color: 'blue' },
    ],
  },
  hardware: {
    protocols: ['gree_local'],
    title: { hu: 'Hogyan vezérli a vezérlő?', en: 'How does the controller control it?' },
    paragraphs: [{
      hu: 'A klíma Wi-Fi-modulja a helyi hálózaton, felhő és fiók nélkül fogadja a parancsokat (Gree-protokoll, UDP). A vezérlő magától megtalálja a hálózaton, párosításkor saját kulcsot kér tőle, utána néhány másodpercenként lekérdezi az állapotát: a távirányítóval vagy a gyártói appal tett változás így pár másodpercen belül látszik.',
      en: 'The unit’s Wi-Fi module takes commands on the local network, without a cloud or account (the Gree protocol, UDP). The controller finds it on the network by itself, asks it for a key of its own when pairing, then reads its state every few seconds: a change made with the remote or the maker’s app shows within seconds.',
    }],
  },
});
