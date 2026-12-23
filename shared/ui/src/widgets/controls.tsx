import { Box, Slider, Stack, Switch, Typography, type SwitchProps } from '@mui/material';
import BrightnessLowOutlined from '@mui/icons-material/BrightnessLowOutlined';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { useMessages } from '../i18n';
import { platformMessages } from '../messages';
import type { ActuatorDevice } from '../types';
import { controlsEnabled, type DeviceViewProps } from './definition';
import { useLiveControl } from './liveControl';

type ActuatorView = DeviceViewProps<ActuatorDevice>;

/** "Bekapcsolva", "Folyamatban · BE", "Utolsó: KI" (offline) … in the current language. */
export function usePowerStatus() {
  const t = useMessages(platformMessages);
  return useCallback(({ device, online, pending, pendingLabel }: ActuatorView) => {
    const state = device.on === null ? null : device.on ? t('stateOn') : t('stateOff');
    if (!online) return state ? t('lastState', { state }) : t('noData');
    if (pending) return pendingLabel ?? t('pendingState', { state: state ?? '?' });
    return state === null ? t('noData') : device.on ? t('on') : t('off');
  }, [t]);
}

/** The on/off switch; its accessible name is "<device name> kapcsoló" / "… switch". */
export function PowerSwitch({ view, size }: { view: ActuatorView; size?: SwitchProps['size'] }) {
  const t = useMessages(platformMessages);
  const { device, send } = view;
  return (
    <Switch size={size} checked={device.on === true}
      disabled={!controlsEnabled(view) || device.on === null}
      inputProps={{ 'aria-label': t('switchLabel', { name: device.name }) }}
      onChange={(_, checked) => send({ on: checked })} />
  );
}

/** Brightness 0–100, usable while the lamp is on. */
export function BrightnessSlider({ view, showValue = true }: { view: ActuatorView; showValue?: boolean }) {
  const t = useMessages(platformMessages);
  const { device } = view;
  const live = useLiveControl(view);
  const [value, setValue] = useState(device.brightness ?? 0);
  useEffect(() => setValue(device.brightness ?? 0), [device.brightness]);
  const disabled = !controlsEnabled(view) || device.on !== true;
  return (
    <Stack direction="row" spacing={1.5} alignItems="center">
      <BrightnessLowOutlined fontSize="small" color={disabled ? 'disabled' : 'action'} aria-hidden />
      <Slider size="small" aria-label={t('brightnessLabel', { name: device.name })} min={0} max={100} step={1}
        value={value} disabled={disabled} color={view.online && device.on ? 'warning' : 'primary'}
        onChange={(_, next) => {
          if (typeof next === 'number') {
            setValue(next);
            if (next > 0) live.drag({ brightness: next });
          }
        }}
        onChangeCommitted={(_, next) => typeof next === 'number' && live.commit({ brightness: next })} />
      {showValue && (
        <Typography variant="body2" color="text.secondary" sx={{ minWidth: 40, textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>
          {value}%
        </Typography>
      )}
    </Stack>
  );
}

/** Label/value rows for the details section of a full view. */
export function InfoList({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <Box component="dl" sx={{ m: 0, display: 'grid', gridTemplateColumns: 'auto 1fr', columnGap: 3, rowGap: 1 }}>
      {rows.map(([label, value]) => (
        <Box key={label} sx={{ display: 'contents' }}>
          <Typography component="dt" variant="body2" color="text.secondary">{label}</Typography>
          <Typography component="dd" variant="body2" sx={{ m: 0, fontVariantNumeric: 'tabular-nums' }}>{value}</Typography>
        </Box>
      ))}
    </Box>
  );
}
