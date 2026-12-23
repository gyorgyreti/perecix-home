/** What the Screens pages share: loading the user's Screens, the background picker, the types' names. */
import Check from '@mui/icons-material/Check';
import UploadOutlined from '@mui/icons-material/UploadOutlined';
import { Box, Button, ButtonBase, Stack, Tooltip, Typography } from '@mui/material';
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import {
  ApiError, BUILTIN_BACKGROUNDS, builtinBackgroundUrl, SCREEN_TYPES, screenBackground, screenBackgroundSource, useMessages,
  type Screen, type ScreenTile, type ScreenTypeId, type WidgetSize,
} from '@george-home/shared-ui';
import type { CentralApi } from '../data/api';
import { screensMessages, type ScreensKey } from '../screensMessages';

/** A device (or one channel of it) that can be put on a Screen. */
export interface ScreenDeviceOption {
  target: string;
  device_id: string;
  name: string;
  location: string;
  sizes: WidgetSize[];
  defaultSize: WidgetSize;
  /** A camera with live video: its tile may play it. */
  camera?: boolean;
}

/** The widget of a tile's device as the user sees it now, or null when they may not see it (any more). */
export type RenderTile = (tile: ScreenTile, editing: boolean) => ReactNode | null;

export function useScreens(api: CentralApi, refreshKey?: string) {
  const [screens, setScreens] = useState<Screen[] | null>(null);
  const [error, setError] = useState('');
  const reload = useCallback(async () => {
    if (!api.listScreens) return;
    try {
      setScreens(await api.listScreens());
      setError('');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  }, [api]);
  useEffect(() => { void reload(); }, [reload, refreshKey]);
  return { screens, setScreens, error, reload };
}

export function useTypeText() {
  const t = useMessages(screensMessages);
  return (type: ScreenTypeId) => {
    const { aspect, cols, rows } = SCREEN_TYPES[type];
    return { name: t(`type_${type}` as ScreensKey), hint: t('typeHint', { aspect: `${String(aspect[0]).replace('.', ',')}:${String(aspect[1]).replace('.', ',')}`, cols, rows }) };
  };
}

/** A Screen's background as CSS (for previews and swatches). */
export function backgroundOf(api: CentralApi, value: string) {
  return screenBackground(value, imageId => api.screenImageUrl?.(imageId) ?? '');
}

/** A Screen's background picture's address (for the board, which also measures its brightness). */
export function sourceOf(api: CentralApi, value: string) {
  return screenBackgroundSource(value, imageId => api.screenImageUrl?.(imageId) ?? '');
}

/** The built-in backgrounds as swatches, the uploaded picture (if any), and an upload button (when given). */
export function BackgroundPicker({ api, value, onChange, onUpload }: {
  api: CentralApi; value: string; onChange: (value: string) => void; onUpload?: (file: File) => void;
}) {
  const t = useMessages(screensMessages);
  const input = useRef<HTMLInputElement>(null);
  const swatch = (key: string, label: string, image: string) => (
    <Tooltip key={key} title={label}>
      <ButtonBase aria-label={label} aria-pressed={value === key} onClick={() => onChange(key)}
        sx={{ width: 72, height: 48, borderRadius: 2, backgroundImage: image, backgroundSize: 'cover', position: 'relative',
          outline: value === key ? '3px solid' : '1px solid', outlineColor: value === key ? 'primary.main' : 'divider', outlineOffset: 2 }}>
        {value === key && (
          <Box sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', color: 'common.white' }}>
            <Check sx={{ filter: 'drop-shadow(0 1px 2px rgba(0,0,0,0.6))' }} />
          </Box>
        )}
      </ButtonBase>
    </Tooltip>
  );
  return (
    <Stack gap={1}>
      <Stack direction="row" gap={1.5} flexWrap="wrap" alignItems="center">
        {BUILTIN_BACKGROUNDS.map(id => swatch(`builtin:${id}`, t(`bg_${id}` as ScreensKey), builtinBackgroundUrl(id)))}
        {value.startsWith('image:') && swatch(value, t('bg_image'), backgroundOf(api, value))}
        {onUpload && (
          <>
            <Button size="small" variant="outlined" startIcon={<UploadOutlined />} onClick={() => input.current?.click()}>{t('upload')}</Button>
            <input ref={input} type="file" hidden accept="image/png,image/jpeg,image/webp"
              onChange={event => { const file = event.target.files?.[0]; event.target.value = ''; if (file) onUpload(file); }} />
          </>
        )}
      </Stack>
      {onUpload && <Typography variant="caption" color="text.secondary">{t('uploadHint')}</Typography>}
    </Stack>
  );
}

/** A refused upload in the user's words. */
export function uploadError(reason: unknown, t: (key: ScreensKey) => string) {
  if (reason instanceof ApiError && reason.code === 'image_too_large') return t('tooLarge');
  if (reason instanceof ApiError && reason.code === 'invalid_image') return t('badImage');
  return t('uploadFailed');
}

/** Checked in the browser before sending (the central checks again). */
export function precheckImage(file: File, t: (key: ScreensKey) => string) {
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) return t('badImage');
  if (file.size > 3 * 1024 * 1024) return t('tooLarge');
  return '';
}
