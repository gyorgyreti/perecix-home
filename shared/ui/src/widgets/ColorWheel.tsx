import { Box, Slider, Stack, Typography } from '@mui/material';
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { defineMessages, useMessages } from '../i18n';
import { LIVE_INTERVAL_MS } from './liveControl';

/**
 * A colour picker for any light whose colour can be changed: a wheel to drag on (hue around it, saturation
 * from the white middle out), a brightness slider coloured by the choice, and quick colours.
 *
 * Dragging only moves the preview; the colour is sent once, when it is let go (`onColor`), and so is the
 * brightness (`onBrightness`): a light over Bluetooth or a cloud cannot take a command for every pixel moved.
 */

const messages = defineMessages({
  hu: {
    wheel: 'Színkerék', wheelText: 'árnyalat {hue}°, telítettség {sat}%', brightness: 'Fényerő', swatch: 'Szín: {color}',
  },
  en: {
    wheel: 'Colour wheel', wheelText: 'hue {hue}°, saturation {sat}%', brightness: 'Brightness', swatch: 'Colour: {color}',
  },
});

export const LIGHT_SWATCHES = ['#ff0000', '#ff5a00', '#ffc800', '#00ff00', '#00ffff', '#0000ff', '#a000ff', '#ff2878', '#ff8c28', '#ffffff'];

/** #rrggbb -> hue 0-360, saturation 0-1 (value is the brightness, kept apart). */
export function hexToHueSat(hex: string): { hue: number; sat: number } {
  const value = /^#?([0-9a-f]{6})$/i.exec(hex)?.[1] ?? 'ffffff';
  const [r, g, b] = [0, 2, 4].map(i => parseInt(value.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b), min = Math.min(r, g, b), delta = max - min;
  let hue = 0;
  if (delta) {
    if (max === r) hue = ((g - b) / delta) % 6;
    else if (max === g) hue = (b - r) / delta + 2;
    else hue = (r - g) / delta + 4;
  }
  return { hue: (hue * 60 + 360) % 360, sat: max ? delta / max : 0 };
}

/** Hue 0-360 and saturation 0-1 at full value -> #rrggbb. */
export function hueSatToHex(hue: number, sat: number): string {
  const f = (n: number) => {
    const k = (n + hue / 60) % 6;
    return Math.round(255 * (1 - sat * Math.max(0, Math.min(k, 4 - k, 1))));
  };
  return `#${[f(5), f(3), f(1)].map(v => v.toString(16).padStart(2, '0')).join('')}`;
}

export interface ColorWheelProps {
  /** The light's colour at full brightness (#rrggbb). */
  color: string;
  /** 0-100; leave out for a light without brightness. */
  brightness?: number;
  disabled?: boolean;
  /** Wheel diameter in px. */
  size?: number;
  /** The light's name, for screen readers. */
  name: string;
  onColor: (color: string) => void;
  /** While dragging: the colour now, a few times a second (a light that keeps up shows it live). */
  onColorLive?: (color: string) => void;
  onBrightness?: (brightness: number) => void;
  onBrightnessLive?: (brightness: number) => void;
  swatches?: string[] | false;
}

/** Calls `send` at most every LIVE_INTERVAL_MS (the value let go is left to the release). */
function useLive<T>(send: ((value: T) => void) | undefined) {
  const last = useRef(0);
  return (value: T) => {
    if (!send || Date.now() - last.current < LIVE_INTERVAL_MS) return;
    last.current = Date.now();
    send(value);
  };
}

/** How long a chosen colour stays on the wheel waiting for the light to confirm it. */
const HOLD_MS = 5000;

export function ColorWheel({ color, brightness, disabled, size = 220, name, onColor, onColorLive, onBrightness, onBrightnessLive,
  swatches = LIGHT_SWATCHES }: ColorWheelProps) {
  const t = useMessages(messages);
  const wheel = useRef<HTMLDivElement>(null);
  const [preview, setPreview] = useState(() => hexToHueSat(color));
  const [dragging, setDragging] = useState(false);
  // The colour just chosen stays on the wheel until the light confirms it (or HOLD_MS passes, e.g. it failed):
  // the confirmed state lags behind, and snapping back to it in between looks like the light jumped.
  const [held, setHeld] = useState<string | null>(null);
  const live = useLive(onColorLive);
  useEffect(() => {
    if (held && color.toLowerCase() === held) setHeld(null);
  }, [color, held]);
  useEffect(() => {
    if (!held) return;
    const timer = setTimeout(() => setHeld(null), HOLD_MS);
    return () => clearTimeout(timer);
  }, [held]);
  useEffect(() => { if (!dragging && !held) setPreview(hexToHueSat(color)); }, [color, dragging, held]);
  const choose = (chosen: string) => {
    setHeld(chosen.toLowerCase());
    onColor(chosen);
  };
  const current = hueSatToHex(preview.hue, preview.sat);
  const radius = size / 2;
  // The handle: hue clockwise from the top (the conic gradient's start), saturation out from the middle.
  const angle = (preview.hue * Math.PI) / 180;
  const handleX = radius + Math.sin(angle) * preview.sat * (radius - 2);
  const handleY = radius - Math.cos(angle) * preview.sat * (radius - 2);

  function pick(event: PointerEvent<HTMLDivElement>) {
    const box = wheel.current!.getBoundingClientRect();
    const x = event.clientX - box.left - radius, y = event.clientY - box.top - radius;
    const hue = ((Math.atan2(x, -y) * 180) / Math.PI + 360) % 360;
    const next = { hue, sat: Math.min(1, Math.hypot(x, y) / radius) };
    setPreview(next);
    return next;
  }

  function finish(next: { hue: number; sat: number }) {
    setDragging(false);
    const chosen = hueSatToHex(next.hue, next.sat);
    if (chosen !== color) choose(chosen);
  }

  function keyboard(event: KeyboardEvent<HTMLDivElement>) {
    const steps: Record<string, [number, number]> = { ArrowLeft: [-5, 0], ArrowRight: [5, 0], ArrowUp: [0, 0.05], ArrowDown: [0, -0.05] };
    const step = steps[event.key];
    if (!step) return;
    event.preventDefault();
    const next = { hue: (preview.hue + step[0] + 360) % 360, sat: Math.max(0, Math.min(1, preview.sat + step[1])) };
    setPreview(next);
    choose(hueSatToHex(next.hue, next.sat));
  }

  return (
    <Stack spacing={2} alignItems="center" sx={{ width: '100%', opacity: disabled ? 0.5 : 1 }}>
      <Box ref={wheel} role="slider" tabIndex={disabled ? -1 : 0} aria-label={`${name}: ${t('wheel')}`}
        aria-valuetext={t('wheelText', { hue: Math.round(preview.hue), sat: Math.round(preview.sat * 100) })}
        aria-disabled={disabled}
        onPointerDown={event => {
          if (disabled) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          setDragging(true);
          pick(event);
        }}
        onPointerMove={event => {
          if (!dragging) return;
          const next = pick(event);
          live(hueSatToHex(next.hue, next.sat));
        }}
        onPointerUp={event => { if (dragging) finish(pick(event)); }}
        onPointerCancel={() => setDragging(false)}
        onKeyDown={disabled ? undefined : keyboard}
        sx={{
          width: size, height: size, borderRadius: '50%', position: 'relative', flex: 'none', touchAction: 'none',
          cursor: disabled ? 'default' : 'crosshair', outline: 'none',
          background: 'radial-gradient(circle closest-side, #fff 0%, rgba(255,255,255,0) 100%), conic-gradient(#f00, #ff0, #0f0, #0ff, #00f, #f0f, #f00)',
          boxShadow: 'inset 0 0 0 1px rgba(0,0,0,0.08), 0 8px 24px -12px rgba(0,0,0,0.35)',
          '&:focus-visible': { boxShadow: theme => `0 0 0 3px ${theme.palette.primary.main}` },
        }}>
        <Box aria-hidden sx={{
          position: 'absolute', left: handleX, top: handleY, width: dragging ? 30 : 24, height: dragging ? 30 : 24,
          transform: 'translate(-50%, -50%)', borderRadius: '50%', bgcolor: current, border: '3px solid #fff',
          boxShadow: '0 1px 6px rgba(0,0,0,0.45)', transition: dragging ? 'width 120ms, height 120ms' : 'all 200ms', pointerEvents: 'none',
        }} />
      </Box>
      {onBrightness && (
        <LightBrightness name={name} color={current} brightness={brightness ?? 100} disabled={disabled}
          onBrightness={onBrightness} onBrightnessLive={onBrightnessLive} sx={{ width: '100%', maxWidth: Math.max(size, 220) }} />
      )}
      {swatches && (
        <ColorSwatches swatches={swatches} color={color} disabled={disabled}
          onColor={swatch => { setPreview(hexToHueSat(swatch)); choose(swatch); }} />
      )}
    </Stack>
  );
}

/** Brightness 1-100, its track going from dark to the light's colour; sent when let go. Horizontal with its
 * label and value, or vertical (e.g. beside a wheel) with the value under it. */
export function LightBrightness({ name, color, brightness, disabled, onBrightness, onBrightnessLive, vertical, dense, sx }: {
  name: string; color: string; brightness: number; disabled?: boolean; onBrightness: (brightness: number) => void;
  /** While dragging, a few times a second. */
  onBrightnessLive?: (brightness: number) => void;
  /** A tile row: less height around the slider, a smaller thumb. */
  dense?: boolean;
  vertical?: boolean; sx?: object;
}) {
  const t = useMessages(messages);
  const live = useLive(onBrightnessLive);
  const [level, setLevel] = useState(brightness);
  useEffect(() => setLevel(brightness), [brightness]);
  const slider = (
    <Slider value={level} min={1} max={100} disabled={disabled} orientation={vertical ? 'vertical' : 'horizontal'}
      aria-label={`${name}: ${t('brightness')}`} valueLabelDisplay="auto" valueLabelFormat={value => `${value}%`}
      onChange={(_event, value) => { setLevel(value as number); live(value as number); }}
      onChangeCommitted={(_event, value) => onBrightness(value as number)}
      sx={{
        '& .MuiSlider-rail': { opacity: 1, background: `linear-gradient(${vertical ? '0deg' : '90deg'}, #000, ${color})`,
          width: vertical ? 10 : undefined, height: vertical ? undefined : 10, borderRadius: 5 },
        '& .MuiSlider-track': { display: 'none' },
        '& .MuiSlider-thumb': { bgcolor: '#fff', border: '2px solid', borderColor: 'text.primary', width: dense ? 18 : 22, height: dense ? 18 : 22 },
        ...(dense ? { py: 1 } : {}),
      }} />
  );
  if (vertical) {
    return (
      <Stack alignItems="center" spacing={1} sx={{ height: '100%', opacity: disabled ? 0.5 : 1, ...sx }}>
        <Box sx={{ flex: 1, minHeight: 0, py: 1 }}>{slider}</Box>
        <Typography variant="caption" sx={{ fontVariantNumeric: 'tabular-nums' }}>{level}%</Typography>
      </Stack>
    );
  }
  return (
    <Stack direction="row" spacing={2} alignItems="center" sx={sx}>
      <Typography variant="body2" color="text.secondary" sx={{ minWidth: 64 }}>{t('brightness')}</Typography>
      {slider}
      <Typography variant="body2" sx={{ minWidth: 40, textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>{level}%</Typography>
    </Stack>
  );
}

/** A colour that would vanish as a thin ring on a white card (e.g. white itself). */
function veryLight(hex: string) {
  const [r, g, b] = [1, 3, 5].map(index => parseInt(hex.slice(index, index + 2), 16));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 220;
}

/** Quick colours as round buttons: in a wrapping row, or in a column (e.g. beside a wheel). */
export function ColorSwatches({ swatches = LIGHT_SWATCHES, color, disabled, onColor, column, size = 26 }: {
  swatches?: string[]; color?: string; disabled?: boolean; onColor: (color: string) => void; column?: boolean; size?: number;
}) {
  const t = useMessages(messages);
  return (
    <Stack direction={column ? 'column' : 'row'} flexWrap={column ? 'nowrap' : 'wrap'} justifyContent="center" gap={0.75}>
      {swatches.map(swatch => (
        <Box key={swatch} component="button" type="button" disabled={disabled} aria-label={t('swatch', { color: swatch })}
          onClick={() => onColor(swatch)}
          sx={{ width: size, height: size, p: 0, borderRadius: '50%', cursor: disabled ? 'default' : 'pointer', flex: 'none',
            transition: 'transform 80ms, background-color 150ms, opacity 150ms',
            // Active: filled, the chosen one ringed (a light one keeps an edge on any card). Inactive (the light is
            // off): only a thin ring of its colour, so nothing reads as a muddy, half-faded colour.
            ...(disabled
              ? { bgcolor: 'transparent', border: 2, borderColor: veryLight(swatch) ? 'text.disabled' : swatch, opacity: 0.55 }
              : { bgcolor: swatch, border: 2, borderColor: swatch === color ? 'text.primary' : 'divider',
                  boxShadow: swatch === color ? 1 : 'none' }),
            '&:active': { transform: disabled ? 'none' : 'scale(0.9)' } }} />
      ))}
    </Stack>
  );
}
