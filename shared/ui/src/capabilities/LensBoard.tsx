/**
 * A camera with more lenses: their pictures in one box, placed as the lenses are on the device (a dual camera's two
 * halves of one view; a four-lens camera's left, middle and right ones with the lower one under the middle). A grid:
 * each lens at a column and a row, one or more columns wide, cells may stay empty. Every user may arrange it for
 * themselves; an admin's arrangement is everyone's default.
 */
import { Alert, Box, Button, ButtonGroup, IconButton, Stack, Tooltip, Typography } from '@mui/material';
import ArrowBack from '@mui/icons-material/ArrowBack';
import ArrowDownward from '@mui/icons-material/ArrowDownward';
import ArrowForward from '@mui/icons-material/ArrowForward';
import ArrowUpward from '@mui/icons-material/ArrowUpward';
import Dashboard from '@mui/icons-material/Dashboard';
import UnfoldLess from '@mui/icons-material/UnfoldLess';
import UnfoldMore from '@mui/icons-material/UnfoldMore';
import { useState, type ReactNode } from 'react';
import { useMessages } from '../i18n';
import type { CameraLayout } from '../types';
import type { CameraAccess } from './cameraViews';
import { capabilityMessages } from './messages';

/** As server/camera_layout.py allows. */
const MAX_COLUMNS = 6;
const MAX_ROWS = 12;

type Place = CameraLayout['lenses'][number];

/** Two lenses side by side, three or four two by two, more three a row. */
export function defaultLayout(channels: number[]): CameraLayout {
  const columns = channels.length <= 2 ? channels.length : channels.length <= 4 ? 2 : 3;
  return { columns, lenses: channels.map((channel, index) => ({ channel, x: index % columns, y: Math.floor(index / columns), w: 1 })) };
}

const covers = (place: Place, x: number, y: number) => place.y === y && x >= place.x && x < place.x + place.w;
const overlaps = (a: Place, b: Place) => a.y === b.y && a.x < b.x + b.w && b.x < a.x + a.w;

/** Every lens inside the grid and on a place of its own (the first given keeps its place; a lens that does not fit
 * goes to the first free place), the empty rows at the top and between them left out. */
export function settle(layout: CameraLayout, first?: number): CameraLayout {
  const columns = Math.min(MAX_COLUMNS, Math.max(1, layout.columns));
  const order = [...layout.lenses].sort((a, b) => (a.channel === first ? -1 : b.channel === first ? 1 : a.y - b.y || a.x - b.x));
  const placed: Place[] = [];
  for (const lens of order) {
    const w = Math.min(Math.max(1, lens.w), columns);
    let spot: Place = { channel: lens.channel, x: Math.min(Math.max(0, lens.x), columns - w), y: Math.max(0, lens.y), w };
    if (placed.some(other => overlaps(other, spot))) {
      search: for (let y = 0; y < MAX_ROWS * 2; y += 1) {
        for (let x = 0; x + w <= columns; x += 1) {
          const candidate = { ...spot, x, y };
          if (!placed.some(other => overlaps(other, candidate))) { spot = candidate; break search; }
        }
      }
    }
    placed.push(spot);
  }
  const rows = [...new Set(placed.map(place => place.y))].sort((a, b) => a - b);
  const lenses = layout.lenses.map(lens => placed.find(place => place.channel === lens.channel)!)
    .map(place => ({ ...place, y: rows.indexOf(place.y) }));
  return { columns, lenses };
}

/** One lens moved (or made wider): a lens on its new place goes where it was. */
export function move(layout: CameraLayout, channel: number, dx: number, dy: number, dw = 0): CameraLayout {
  // Up from the first row: a new row above the others.
  if (dy < 0 && layout.lenses.find(item => item.channel === channel)!.y === 0) {
    return settle({ columns: layout.columns, lenses: layout.lenses.map(item => (item.channel === channel ? item : { ...item, y: item.y + 1 })) });
  }
  const lens = layout.lenses.find(item => item.channel === channel)!;
  const w = Math.min(layout.columns, Math.max(1, lens.w + dw));
  const next = { channel, w, x: Math.min(Math.max(0, lens.x + dx), layout.columns - w), y: Math.max(0, lens.y + dy) };
  const lenses = layout.lenses.map(item => {
    if (item.channel === channel) return next;
    // A lens in the way swaps with it (to where the moved one was).
    return overlaps(item, next) && dw === 0 ? { ...item, x: Math.min(lens.x, layout.columns - item.w), y: lens.y } : item;
  });
  return settle({ columns: layout.columns, lenses }, channel);
}

/** The layout fits these lenses (every one once): else the default. */
function fitting(layout: CameraLayout | null | undefined, channels: number[]): CameraLayout | null {
  if (!layout || layout.lenses.length !== channels.length || !channels.every(channel => layout.lenses.some(item => item.channel === channel))) return null;
  return settle(layout);
}

export interface LensBoardItem { channel: number; title: string; picture: ReactNode }

export function LensBoard({ lenses, access, action }: { lenses: LensBoardItem[]; access?: CameraAccess['lenses']; action?: ReactNode }) {
  const t = useMessages(capabilityMessages);
  const channels = lenses.map(item => item.channel);
  const saved = fitting(access?.mine, channels) ?? fitting(access?.home, channels);
  const [draft, setDraft] = useState<CameraLayout | null>(null);
  const [failed, setFailed] = useState(false);
  const layout = draft ?? saved ?? defaultLayout(channels);
  // An admin's arrangement is everyone's default (theirs too: their own one goes); another user's is their own.
  const save = (value: CameraLayout | null) => {
    setFailed(false);
    const done = access!.admin
      ? (access!.mine ? access!.save!(null, 'mine') : Promise.resolve()).then(() => access!.save!(value, 'home'))
      : access!.save!(value, 'mine');
    void done.then(() => setDraft(null)).catch(() => setFailed(true));
  };
  const resettable = access?.admin ? !!(access.home || access.mine) : !!access?.mine;
  const rows = Math.max(...layout.lenses.map(item => item.y)) + 1;
  const arrow = (lens: Place, key: string, label: string, icon: ReactNode, dx: number, dy: number, dw = 0, off = false) => (
    <Tooltip title={label}>
      <span>
        <IconButton size="small" aria-label={label} data-testid={`lens-${lens.channel}-${key}`} disabled={off}
          onClick={() => setDraft(move(layout, lens.channel, dx, dy, dw))}>{icon}</IconButton>
      </span>
    </Tooltip>
  );
  return (
    <Stack gap={1.5}>
      <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap" useFlexGap>
        {draft ? (
          <>
            <Typography variant="body2" color="text.secondary">{t('lensesColumns')}</Typography>
            <ButtonGroup size="small">
              <Button data-testid="lenses-fewer" disabled={layout.columns <= 1} onClick={() => setDraft(settle({ ...layout, columns: layout.columns - 1 }))}>−</Button>
              <Button disabled data-testid="lenses-columns" sx={{ '&.Mui-disabled': { color: 'text.primary' } }}>{layout.columns}</Button>
              <Button data-testid="lenses-more" disabled={layout.columns >= MAX_COLUMNS} onClick={() => setDraft(settle({ ...layout, columns: layout.columns + 1 }))}>+</Button>
            </ButtonGroup>
            <Box sx={{ flexGrow: 1 }} />
            <Button size="small" onClick={() => { setDraft(null); setFailed(false); }}>{t('lensesCancel')}</Button>
            {resettable && <Button size="small" data-testid="lenses-reset" onClick={() => save(null)}>{t('lensesReset')}</Button>}
            <Button size="small" variant="contained" data-testid="lenses-save" onClick={() => save(layout)}>{t('lensesSave')}</Button>
          </>
        ) : (
          <>
            {action}
            <Box sx={{ flexGrow: 1 }} />
            {access?.save && (
              <Button size="small" startIcon={<Dashboard />} data-testid="lenses-arrange" onClick={() => setDraft(layout)}
                sx={{ display: { xs: 'none', md: 'inline-flex' } }}>{t('lensesArrange')}</Button>
            )}
          </>
        )}
      </Stack>
      {draft && <Typography variant="caption" color="text.secondary">{t(access?.admin ? 'lensesHelpAdmin' : 'lensesHelp')}</Typography>}
      {failed && <Alert severity="error" onClose={() => setFailed(false)}>{t('lensesFailed')}</Alert>}
      <Box data-testid="lenses-grid" data-columns={layout.columns}
        sx={{ display: 'grid', gap: 1.5, alignItems: 'start',
          gridTemplateColumns: { xs: '1fr', md: `repeat(${layout.columns}, minmax(0, 1fr))` },
          gridTemplateRows: { md: draft ? `repeat(${rows}, auto)` : undefined } }}>
        {[...lenses].sort((a, b) => {
          const pa = layout.lenses.find(item => item.channel === a.channel)!, pb = layout.lenses.find(item => item.channel === b.channel)!;
          return pa.y - pb.y || pa.x - pb.x;  // the reading order: a phone shows them one below the other so
        }).map(item => {
          const place = layout.lenses.find(lens => lens.channel === item.channel)!;
          const free = (x: number, y: number) => !layout.lenses.some(other => other.channel !== item.channel && covers(other, x, y));
          const alone = !layout.lenses.some(other => other.channel !== item.channel && other.y === place.y);
          return (
            <Stack key={item.channel} gap={0.5} data-testid={`lens-cell-${item.channel}`} data-x={place.x} data-y={place.y} data-w={place.w}
              sx={{ gridColumn: { md: `${place.x + 1} / span ${place.w}` }, gridRow: { md: `${place.y + 1}` }, position: 'relative',
                ...(draft ? { outline: '2px dashed', outlineColor: 'primary.main', outlineOffset: 4, borderRadius: 1 } : {}) }}>
              <Stack direction="row" alignItems="center" gap={0.5} flexWrap="wrap" useFlexGap>
                <Typography variant="overline" color="text.secondary" sx={{ mr: 'auto' }}>{item.title}</Typography>
              {draft && (
                <Stack direction="row" gap={0.25} flexWrap="wrap" useFlexGap>
                  {arrow(place, 'left', t('lensesLeft'), <ArrowBack fontSize="small" />, -1, 0, 0, place.x === 0)}
                  {arrow(place, 'up', t('lensesUp'), <ArrowUpward fontSize="small" />, 0, -1, 0, place.y === 0 && alone)}
                  {arrow(place, 'down', t('lensesDown'), <ArrowDownward fontSize="small" />, 0, 1, 0, place.y >= MAX_ROWS - 1 || (place.y === rows - 1 && alone))}
                  {arrow(place, 'right', t('lensesRight'), <ArrowForward fontSize="small" />, 1, 0, 0, place.x + place.w >= layout.columns)}
                  {arrow(place, 'narrower', t('lensesNarrower'), <UnfoldLess fontSize="small" sx={{ transform: 'rotate(90deg)' }} />, 0, 0, -1, place.w <= 1)}
                  {arrow(place, 'wider', t('lensesWider'), <UnfoldMore fontSize="small" sx={{ transform: 'rotate(90deg)' }} />, 0, 0, 1,
                    place.x + place.w >= layout.columns || !free(place.x + place.w, place.y))}
                </Stack>
              )}
              </Stack>
              {item.picture}
            </Stack>
          );
        })}
      </Box>
    </Stack>
  );
}
