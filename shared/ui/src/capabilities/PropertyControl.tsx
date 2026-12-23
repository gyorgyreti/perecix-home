import { uiLocale } from '../i18n';
/**
 * Layer 1: one control per property TYPE, driven only by the catalogue's description of the property.
 * Any property of any capability can be shown and set with these, so a rarely used setting of a driver
 * written blind still has a usable control.
 */
import { Box, Button, ButtonGroup, MenuItem, Slider, Stack, Switch, TextField, ToggleButton, ToggleButtonGroup,
  Typography } from '@mui/material';
import { useEffect, useRef, useState } from 'react';
import { useMessages } from '../i18n';
import { ColorWheel } from '../widgets/ColorWheel';
import { CONFIRM_AFTER_MS, LIVE_INTERVAL_MS } from '../widgets/liveControl';
import { capabilityMessages } from './messages';
import { writable, type PropertySpec, type PropertyValue } from './model';

export type SetValues = (values: Record<string, PropertyValue>) => void;

/** How long a value the user set is shown while the device has not confirmed it. */
const PENDING_MS = 6000;

/** A time of day field: its own draft while typed (the device's answers do not overwrite it), sent when left. */
function TimeControl({ name, label, value, disabled, onSet }: { name: string; label: string; value: string; disabled: boolean;
  onSet: (value: string) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const finish = () => {
    if (draft !== null && /^\d\d:\d\d$/.test(draft) && draft !== value) onSet(draft);
    setDraft(null);
  };
  return (
    <Stack direction="row" alignItems="center" justifyContent="space-between" gap={2}>
      <Typography variant="body2">{label}</Typography>
      <TextField size="small" type="time" value={draft ?? value} disabled={disabled}
        inputProps={{ 'aria-label': name, step: 60 }} sx={{ minWidth: 130 }}
        onChange={event => setDraft(event.target.value)} onBlur={finish}
        onKeyDown={event => { if (event.key === 'Enter') (event.target as HTMLInputElement).blur(); }} />
    </Stack>
  );
}

/**
 * How continuous controls send (the same rules as useLiveControl): while dragging, live values a few times a
 * second, no answer awaited; on release the confirmed value; a click goes live at once and is confirmed when
 * nothing new came for CONFIRM_AFTER_MS.
 */
export function useLiveSet(onSet: SetValues, onLive?: SetValues) {
  const last = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout>>();
  const waiting = useRef<Record<string, PropertyValue>>();
  const handlers = useRef({ onSet, onLive });
  handlers.current = { onSet, onLive };
  useEffect(() => () => {
    clearTimeout(timer.current);
    if (waiting.current) handlers.current.onSet(waiting.current);
  }, []);
  return {
    drag(values: Record<string, PropertyValue>) {
      if (!handlers.current.onLive || Date.now() - last.current < LIVE_INTERVAL_MS) return;
      last.current = Date.now();
      handlers.current.onLive(values);
    },
    commit(values: Record<string, PropertyValue>) {
      clearTimeout(timer.current);
      waiting.current = undefined;
      handlers.current.onSet(values);
    },
    tap(values: Record<string, PropertyValue>) {
      if (!handlers.current.onLive) return handlers.current.onSet(values);
      handlers.current.onLive(values);
      clearTimeout(timer.current);
      waiting.current = values;
      timer.current = setTimeout(() => {
        waiting.current = undefined;
        handlers.current.onSet(values);
      }, CONFIRM_AFTER_MS);
    },
  };
}

export interface PropertyControlProps {
  spec: PropertySpec;
  value: PropertyValue | undefined;
  /** The text in front of the control (the property's name in the current language). */
  label: string;
  /** Label of each enum value (default: the id itself). */
  valueLabel?: (value: string) => string;
  /** The device cannot report this state: on/off becomes two buttons. */
  assumed?: boolean;
  /** The control's name for screen readers (default: the label), e.g. "Lámpa kapcsoló". */
  ariaLabel?: string;
  disabled?: boolean;
  onSet: SetValues;
  onLive?: SetValues;
}

/** A value as text with its unit ("12.3 W", "Be", "–"). */
export function formatValue(spec: PropertySpec, value: PropertyValue | undefined, t: (key: 'on' | 'off' | 'unknown') => string,
  valueLabel?: (value: string) => string) {
  if (value === null || value === undefined) return t('unknown');
  if (spec.type === 'bool') return value ? t('on') : t('off');
  if (spec.type === 'enum' && typeof value === 'string') return valueLabel ? valueLabel(value) : value;
  if (spec.type === 'number' && typeof value === 'number' && spec.unit === 's' && value >= 60) {
    // A duration (an uptime, a recording's time after motion): its two largest parts, "3 nap 4 ó", "1 p 30 mp"
    // ("3 d 4 h", "1 min 30 s" in English).
    const [day, hour, minute, second] = uiLocale().startsWith('hu') ? ['nap', 'ó', 'p', 'mp'] : ['d', 'h', 'min', 's'];
    const parts = [[Math.floor(value / 86400), day], [Math.floor(value % 86400 / 3600), hour], [Math.floor(value % 3600 / 60), minute],
      [Math.floor(value % 60), second]] as const;
    const first = parts.findIndex(([amount]) => amount > 0);
    return parts.slice(first, first + 2).filter(([amount]) => amount > 0).map(([amount, unit]) => `${amount} ${unit}`).join(' ');
  }
  if (spec.type === 'number' && typeof value === 'number') {
    const text = Number.isInteger(value) ? String(value) : value.toLocaleString(uiLocale(), { maximumFractionDigits: 3 });
    return spec.unit ? (spec.unit === '%' || spec.unit === '°' ? `${text}${spec.unit}` : `${text} ${spec.unit}`) : text;
  }
  // A driver's own words (a fault's names: "tip_over", "overheat, tip_over"): each in the UI's language; free text
  // (a message from the network operator) as it is.
  if (spec.type === 'text' && typeof value === 'string' && valueLabel && /^[a-z0-9_]+(, [a-z0-9_]+)*$/.test(value)) {
    return value.split(', ').map(word => valueLabel(word)).join(', ');
  }
  return String(value);
}

export function PropertyControl({ spec, value, label, valueLabel, assumed, ariaLabel, disabled, onSet, onLive }: PropertyControlProps) {
  const name = ariaLabel ?? label;
  const t = useMessages(capabilityMessages);
  const live = useLiveSet(onSet, spec.live ? onLive : undefined);
  const [dragged, setDragged] = useState<number | null>(null);
  // What the user set last, shown until the device confirms it (or PENDING_MS passes): an answer to an earlier
  // step (a slider moved with the arrow keys, a time typed) must not jump the control back meanwhile.
  const [pending, setPending] = useState<{ value: PropertyValue } | null>(null);
  useEffect(() => {
    setDragged(null);
    setPending(current => (current && current.value !== value ? current : null));
  }, [value]);
  useEffect(() => {
    if (!pending) return undefined;
    const timer = setTimeout(() => setPending(null), PENDING_MS);
    return () => clearTimeout(timer);
  }, [pending]);
  const send = (values: Record<string, PropertyValue>, commit: (values: Record<string, PropertyValue>) => void) => {
    setPending({ value: values[spec.name] });
    commit(values);
  };
  const shownValue = pending ? pending.value : value;
  const canSet = writable(spec) && !disabled;

  if (!writable(spec)) {
    return (
      <Stack direction="row" justifyContent="space-between" gap={2}>
        <Typography variant="body2" color="text.secondary">{label}</Typography>
        <Typography variant="body2" sx={{ fontVariantNumeric: 'tabular-nums' }}>{formatValue(spec, value, t, valueLabel)}</Typography>
      </Stack>
    );
  }

  if (spec.type === 'bool') {
    return (
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={2}>
        <Typography variant="body2">{label}</Typography>
        {assumed ? (
          <ButtonGroup size="small" disabled={!canSet} aria-label={name}>
            <Button onClick={() => onSet({ [spec.name]: true })}>{t('on')}</Button>
            <Button onClick={() => onSet({ [spec.name]: false })}>{t('off')}</Button>
          </ButtonGroup>
        ) : (
          <Switch checked={value === true} disabled={!canSet || value === null || value === undefined}
            inputProps={{ 'aria-label': name }} onChange={(_, checked) => onSet({ [spec.name]: checked })} />
        )}
      </Stack>
    );
  }

  if (spec.type === 'number' && spec.min !== undefined && spec.max !== undefined) {
    // No value now (e.g. a lamp's colour temperature while it shows a colour): no number and no thumb, a touch sets one.
    const unknown = dragged === null && typeof shownValue !== 'number';
    const current = dragged ?? (typeof shownValue === 'number' ? shownValue : (spec.min + spec.max) / 2);
    return (
      <Box>
        <Stack direction="row" justifyContent="space-between">
          <Typography variant="body2">{label}</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>
            {unknown ? '–' : formatValue(spec, current, t)}
          </Typography>
        </Stack>
        <Slider size="small" value={current} min={spec.min} max={spec.max} step={spec.step ?? 1}
          shiftStep={(spec.step ?? 1) * 10} disabled={!canSet}
          aria-label={name} aria-valuetext={unknown ? '–' : undefined}
          sx={unknown ? { '& .MuiSlider-thumb, & .MuiSlider-track': { opacity: 0 } } : undefined}
          onChange={(_, next) => { if (typeof next === 'number') { setDragged(next); live.drag({ [spec.name]: next }); } }}
          onChangeCommitted={(_, next) => typeof next === 'number' && send({ [spec.name]: next }, live.commit)} />
      </Box>
    );
  }

  if (spec.type === 'enum' && spec.values && spec.values.length) {
    const options = spec.nullable ? ['', ...spec.values] : spec.values;
    const shown = (option: string) => (option === '' ? t('none') : valueLabel ? valueLabel(option) : option);
    if (options.length <= 4) {
      // Long names (a plug's indicator light) go under the label on a phone, the options across the width.
      const long = options.reduce((sum, option) => sum + shown(option).length, 0) > 24;
      return (
        <Stack direction={long ? { xs: 'column', sm: 'row' } : 'row'} alignItems={long ? { xs: 'stretch', sm: 'center' } : 'center'}
          justifyContent="space-between" gap={long ? { xs: 1, sm: 2 } : 2}>
          <Typography variant="body2">{label}</Typography>
          <ToggleButtonGroup size="small" exclusive value={value ?? ''} disabled={!canSet} aria-label={label}
            sx={long ? { '& .MuiToggleButton-root': { flex: { xs: 1, sm: 'initial' } } } : undefined}
            onChange={(_, next: string | null) => next !== null && live.tap({ [spec.name]: next === '' ? null : next })}>
            {options.map(option => <ToggleButton key={option} value={option}>{shown(option)}</ToggleButton>)}
          </ToggleButtonGroup>
        </Stack>
      );
    }
    // A long list: its name left, the chosen value in a compact drop-down right (stacked on a phone).
    return (
      <Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ xs: 'stretch', sm: 'center' }} justifyContent="space-between" gap={{ xs: 0.75, sm: 2 }}>
        <Typography variant="body2">{label}</Typography>
        <TextField select size="small" value={value ?? ''} disabled={!canSet} sx={{ minWidth: { sm: 220 } }}
          inputProps={{ 'aria-label': name }}
          SelectProps={{ MenuProps: { slotProps: { paper: { sx: { maxHeight: 360 } } } } }}
          onChange={event => live.tap({ [spec.name]: event.target.value === '' ? null : event.target.value })}>
          {options.map(option => <MenuItem key={option} value={option}>{shown(option)}</MenuItem>)}
        </TextField>
      </Stack>
    );
  }

  if (spec.type === 'color') {
    const color = typeof value === 'string' ? value : '#ffffff';
    return (
      <Stack alignItems="center" gap={1.5}>
        <ColorWheel color={color} name={label} disabled={!canSet} size={200}
          onColor={next => live.commit({ [spec.name]: next })}
          onColorLive={spec.live ? next => live.drag({ [spec.name]: next }) : undefined} />
      </Stack>
    );
  }

  // A time of day (HH:MM): typed or picked here, sent once when the field is left (or on Enter), not at every key.
  if (spec.time) {
    return <TimeControl name={name} label={label} value={typeof shownValue === 'string' ? shownValue : ''} disabled={!canSet}
      onSet={next => send({ [spec.name]: next }, onSet)} />;
  }

  // Text, or a number without a range: shown, and set as typed.
  return (
    <TextField size="small" fullWidth label={label} defaultValue={value ?? ''} disabled={!canSet}
      type={spec.type === 'number' ? 'number' : 'text'}
      onBlur={event => {
        const raw = event.target.value;
        onSet({ [spec.name]: spec.type === 'number' ? (raw === '' ? null : Number(raw)) : raw });
      }} />
  );
}
