/**
 * Editing a Screen: its grid with the tiles, the user's devices beside it. A device is dragged onto a free place (or
 * added with a click at the first free one); a tile is dragged to another place, its size changed or taken off.
 * A tile cannot be put where another one is or over the grid's edge (the cells under it turn red). The layout, the
 * background (chosen or uploaded) and the tiles' look are saved together with the Save button; leaving with unsaved
 * changes asks first.
 */
import { DndContext, DragOverlay, PointerSensor, pointerWithin, useDraggable, useDroppable, useSensor, useSensors,
  type DragEndEvent, type DragMoveEvent, type DragStartEvent } from '@dnd-kit/core';
import Add from '@mui/icons-material/Add';
import ArrowBack from '@mui/icons-material/ArrowBack';
import Close from '@mui/icons-material/Close';
import Videocam from '@mui/icons-material/Videocam';
import SaveOutlined from '@mui/icons-material/SaveOutlined';
import EditOutlined from '@mui/icons-material/EditOutlined';
import { Alert, Box, Button, Card, Chip, FormControlLabel, MenuItem, Switch, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, IconButton, Snackbar, TextField, List, ListItem, ListItemButton, ListItemText, ListSubheader, Stack,
  ToggleButton, ToggleButtonGroup, Tooltip, Typography } from '@mui/material';
import { useEffect, useMemo, useRef, useState } from 'react';
import {
  CameraTileLive, freePlace, GlassTile, NoAccessTile, SCREEN_TARGET, type NightDimming, SCREEN_SPANS, SCREEN_TYPES, ScreenBoard, tileFits, tileKey, useMessages,
  type Screen, type ScreenTile, type WidgetSize,
} from '@george-home/shared-ui';
import type { CentralApi } from '../data/api';
import { screensMessages } from '../screensMessages';
import { BackgroundPicker, sourceOf, precheckImage, uploadError, type RenderTile, type ScreenDeviceOption } from './screenParts';

type Dragged = { tile: ScreenTile; fromList: boolean; name: string; grab: [number, number] };
type Candidate = { col: number; row: number; size: WidgetSize; fits: boolean };

function Cell({ col, row, mark }: { col: number; row: number; mark?: 'ok' | 'bad' }) {
  const { setNodeRef } = useDroppable({ id: `cell|${col}|${row}`, data: { col, row } });
  return (
    <Box ref={setNodeRef} sx={{
      gridColumn: col + 1, gridRow: row + 1, borderRadius: '14px', border: '1px dashed rgba(255,255,255,0.45)',
      bgcolor: mark === 'ok' ? 'rgba(76, 175, 80, 0.35)' : mark === 'bad' ? 'rgba(244, 67, 54, 0.45)' : 'rgba(255,255,255,0.08)',
      transition: 'background-color 120ms',
    }} />
  );
}

const ARROWS: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };

function PlacedTile({ tile, name, node, sizes, live, onSize, onRemove, onMove }: {
  tile: ScreenTile; name: string; node: React.ReactNode | null; sizes: WidgetSize[];
  /** A camera's tile: its live video on or off (`full`: the Screen has as many as it may). */
  live?: { full: boolean; limit: number; onToggle: () => void };
  onSize: (size: WidgetSize) => void; onRemove: () => void; onMove: (by: [number, number]) => void;
}) {
  const t = useMessages(screensMessages);
  const { setNodeRef, attributes, listeners, isDragging } = useDraggable({ id: `tile|${tileKey(tile)}`, data: { tile, name } });
  const stop = { onPointerDown: (event: React.PointerEvent) => event.stopPropagation() };
  return (
    <Box ref={setNodeRef} {...attributes} {...listeners} aria-label={name} aria-description={t('moveHint')}
      onKeyDown={event => { const by = ARROWS[event.key]; if (by && event.target === event.currentTarget) { event.preventDefault(); onMove(by); } }}
      sx={{ position: 'relative', height: '100%', cursor: 'grab', touchAction: 'none', opacity: isDragging ? 0.35 : 1,
        '& .MuiCard-root': { pointerEvents: 'none' }, '&:focus-visible': { outline: '3px solid', outlineColor: 'primary.main', borderRadius: '18px' } }}>
      {/* No live video while editing (its picture now and then is enough to place it). */}
      {node ? <CameraTileLive.Provider value={false}><GlassTile>{node}</GlassTile></CameraTileLive.Provider> : <NoAccessTile text={t('noAccess')} />}
      <Stack direction="row" gap={0.5} alignItems="center" {...stop}
        sx={{ position: 'absolute', right: 8, bottom: 8, p: 0.5, borderRadius: 2, bgcolor: 'background.paper', boxShadow: 3, zIndex: 2 }}>
        {sizes.length > 1 && (
          <ToggleButtonGroup size="small" exclusive value={tile.size} aria-label={`${t('size')}: ${name}`}
            onChange={(_, next: WidgetSize | null) => next && onSize(next)}>
            {sizes.map(size => (
              <ToggleButton key={size} value={size} sx={{ px: 1, py: 0.25, fontSize: 12 }}>
                {t(size === 'small' ? 'sizeSmall' : size === 'medium' ? 'sizeMedium' : 'sizeLarge')}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        )}
        {live && (
          <Tooltip title={!tile.live && live.full ? t('liveFull', { count: live.limit }) : t('liveHint')}>
            <span>
              <ToggleButton size="small" value="live" selected={tile.live === true} data-testid="screen-tile-live"
                aria-label={`${t('live')}: ${name}`} disabled={!tile.live && live.full} onChange={live.onToggle}
                sx={{ px: 1, py: 0.25, fontSize: 12, gap: 0.5 }}><Videocam sx={{ fontSize: 16 }} />{t('live')}</ToggleButton>
            </span>
          </Tooltip>
        )}
        <Tooltip title={t('remove', { name })}>
          <IconButton size="small" aria-label={t('remove', { name })} onClick={onRemove}><Close fontSize="small" /></IconButton>
        </Tooltip>
      </Stack>
    </Box>
  );
}

function DeviceItem({ option, placed, onAdd }: { option: ScreenDeviceOption; placed: boolean; onAdd: () => void }) {
  const t = useMessages(screensMessages);
  const tile: ScreenTile = { target: option.target, device_id: option.device_id, col: 0, row: 0, size: option.defaultSize };
  const { setNodeRef, attributes, listeners } = useDraggable({ id: `add|${tileKey(tile)}`, data: { tile, name: option.name }, disabled: placed });
  return (
    <ListItem disablePadding secondaryAction={placed ? <Chip size="small" label={t('onScreen')} /> : (
      <Tooltip title={t('add', { name: option.name })}>
        <IconButton edge="end" aria-label={t('add', { name: option.name })} onClick={onAdd}><Add /></IconButton>
      </Tooltip>
    )}>
      <ListItemButton ref={setNodeRef} {...attributes} {...listeners} disabled={placed} sx={{ touchAction: 'none', cursor: placed ? 'default' : 'grab' }}>
        <ListItemText primary={option.name} primaryTypographyProps={{ noWrap: true }} />
      </ListItemButton>
    </ListItem>
  );
}

export function ScreenEditor({ api, screen, options, renderTile, onBack, onChanged }: {
  api: CentralApi; screen: Screen; options: ScreenDeviceOption[]; renderTile: RenderTile;
  onBack: () => void; onChanged: () => void;
}) {
  const t = useMessages(screensMessages);
  const [tiles, setTiles] = useState(screen.tiles);
  const [background, setBackground] = useState(screen.background);
  const [tileStyle, setTileStyle] = useState(screen.tile_style ?? 'frosted');
  const [name, setName] = useState(screen.name);
  const [locked, setLocked] = useState(!!screen.locked);
  const [night, setNight] = useState<NightDimming | null>(screen.night ?? null);
  const [naming, setNaming] = useState(false);
  const [error, setError] = useState('');
  const [dragged, setDragged] = useState<Dragged>();
  const [candidate, setCandidate] = useState<Candidate>();
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState('');
  const [leaving, setLeaving] = useState(false);
  // What is saved now; the editor's own state is only replaced when another Screen is opened (a reload of the
  // list must not wipe unsaved changes).
  const savedOf = (item: Screen) => ({ tiles: item.tiles, background: item.background, tileStyle: item.tile_style ?? 'frosted',
    name: item.name, locked: !!item.locked, night: item.night ?? null });
  const saved = useRef(savedOf(screen));
  useEffect(() => {
    saved.current = savedOf(screen);
    setName(screen.name);
    setLocked(!!screen.locked);
    setNight(screen.night ?? null);
    setNaming(false);
    setTiles(screen.tiles);
    setBackground(screen.background);
    setTileStyle(screen.tile_style ?? 'frosted');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [screen.id]);
  const current = { tiles, background, tileStyle, name: name.trim(), locked, night };
  const dirty = JSON.stringify(current) !== JSON.stringify(saved.current);
  useEffect(() => {
    if (!dirty) return undefined;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }));
  const grid = SCREEN_TYPES[screen.type];
  // The Screen's own items (a clock) first, then the user's devices.
  const allOptions = useMemo<ScreenDeviceOption[]>(() => [{ target: SCREEN_TARGET, device_id: 'clock', name: t('clock'),
    location: t('screenItems'), sizes: ['small', 'medium', 'large'], defaultSize: 'medium' }, ...options], [options, t]);
  const byKey = useMemo(() => new Map(allOptions.map(option => [tileKey(option), option])), [allOptions]);
  const nameOf = (tile: ScreenTile) => byKey.get(tileKey(tile))?.name ?? t('noAccess');

  const save = (next: ScreenTile[]) => setTiles(next);

  const commit = async () => {
    setSaving(true);
    try {
      const { tiles: _tiles, ...settings } = current;
      const { tiles: _saved, ...before } = saved.current;
      if (JSON.stringify(settings) !== JSON.stringify(before)) {
        await api.updateScreen?.(screen.id, { name: name.trim(), background, tile_style: tileStyle, locked, night });
      }
      await api.saveScreenTiles?.(screen.id, tiles);
      saved.current = current;
      setName(name.trim());
      setNaming(false);
      setNotice(t('saved'));
      setError('');
      onChanged();
      return true;
    } catch (reason) {
      setError(reason instanceof Error && reason.message ? `${t('saveFailedKeep')} (${reason.message})` : t('saveFailedKeep'));
      return false;
    } finally {
      setSaving(false);
    }
  };

  // Live camera tiles: a large one is live while the Screen has room for one more (the admin's limit).
  const liveLimit = screen.live_limit ?? 4;
  const liveCount = tiles.filter(tile => tile.live).length;
  const withLive = (tile: ScreenTile, others: ScreenTile[]): ScreenTile => {
    const option = byKey.get(tileKey(tile));
    return option?.camera && tile.size === 'large' && others.filter(other => other.live).length < liveLimit ? { ...tile, live: true } : tile;
  };

  const add = (option: ScreenDeviceOption) => {
    // The default size where it fits, else a smaller one that does.
    const sizes = [option.defaultSize, ...(['large', 'medium', 'small'] as WidgetSize[]).filter(size => size !== option.defaultSize && option.sizes.includes(size))];
    for (const size of sizes) {
      const place = freePlace(screen.type, tiles, size);
      if (place) return save([...tiles, withLive({ target: option.target, device_id: option.device_id, size, ...place }, tiles)]);
    }
    setError(t('full'));
  };

  const placeOf = (event: DragMoveEvent | DragEndEvent): Candidate | undefined => {
    const over = event.over?.data.current as { col: number; row: number } | undefined;
    const data = dragged;
    if (!over || !data) return undefined;
    const spot = { col: over.col - data.grab[0], row: over.row - data.grab[1], size: data.tile.size };
    return { ...spot, fits: tileFits(screen.type, tiles, spot, data.fromList ? undefined : tileKey(data.tile)) };
  };

  const onDragStart = (event: DragStartEvent) => {
    const data = event.active.data.current as { tile: ScreenTile; name: string };
    const fromList = String(event.active.id).startsWith('add|');
    let grab: [number, number] = [0, 0];
    // A tile is held where it was grabbed: its top-left cell follows the pointer's offset.
    const pointer = event.activatorEvent as PointerEvent;
    const rect = event.active.rect.current.initial;
    if (!fromList && rect && 'clientX' in pointer) {
      const [width, height] = SCREEN_SPANS[data.tile.size];
      grab = [Math.min(width - 1, Math.floor(((pointer.clientX - rect.left) / rect.width) * width)),
        Math.min(height - 1, Math.floor(((pointer.clientY - rect.top) / rect.height) * height))];
    }
    setDragged({ tile: data.tile, fromList, name: data.name, grab });
  };

  const onDragEnd = (event: DragEndEvent) => {
    const spot = placeOf(event);
    if (spot?.fits && dragged) {
      const moved = { ...dragged.tile, col: spot.col, row: spot.row };
      const others = tiles.filter(tile => tileKey(tile) !== tileKey(dragged.tile));
      save([...others, dragged.fromList ? withLive(moved, others) : moved]);
    } else if (spot && !spot.fits) {
      setError(t('occupied'));
    }
    setDragged(undefined);
    setCandidate(undefined);
  };

  const marks = new Map<string, 'ok' | 'bad'>();
  if (candidate) {
    const [width, height] = SCREEN_SPANS[candidate.size];
    for (let x = 0; x < width; x += 1) for (let y = 0; y < height; y += 1) marks.set(`${candidate.col + x},${candidate.row + y}`, candidate.fits ? 'ok' : 'bad');
  }
  const cells = [];
  for (let row = 0; row < grid.rows; row += 1) {
    for (let col = 0; col < grid.cols; col += 1) cells.push(<Cell key={`${col},${row}`} col={col} row={row} mark={marks.get(`${col},${row}`)} />);
  }
  const placed = new Set(tiles.map(tileKey));
  const locations = [...new Set(allOptions.map(option => option.location))];

  return (
    <Stack gap={2} aria-label={t('editorLabel', { name: screen.name })}>
      <Stack direction="row" alignItems="center" gap={1} flexWrap="wrap">
        <IconButton aria-label={t('back')} onClick={() => (dirty ? setLeaving(true) : onBack())}><ArrowBack /></IconButton>
        {naming ? (
          <TextField autoFocus size="small" label={t('name')} value={name} sx={{ flex: 1, maxWidth: 420 }}
            slotProps={{ htmlInput: { maxLength: 60 } }} error={!name.trim()}
            onChange={event => setName(event.target.value)}
            onKeyDown={event => { if (event.key === 'Enter' || event.key === 'Escape') setNaming(false); }}
            onBlur={() => { if (name.trim()) setNaming(false); }} />
        ) : (
          <Stack direction="row" alignItems="center" sx={{ flex: 1, minWidth: 0 }}>
            <Typography variant="h5" component="h1" noWrap>{name}</Typography>
            <Tooltip title={t('rename')}>
              <IconButton aria-label={t('rename')} onClick={() => setNaming(true)} sx={{ ml: 0.5 }}><EditOutlined fontSize="small" /></IconButton>
            </Tooltip>
          </Stack>
        )}
        {naming && <Box sx={{ flex: 1 }} />}
        {dirty && <Chip size="small" color="warning" variant="outlined" label={t('unsaved')} />}
        <Button variant="contained" startIcon={<SaveOutlined />} disabled={!dirty || saving || !name.trim()} onClick={() => void commit()}>{t('save')}</Button>
      </Stack>
      <BackgroundPicker api={api} value={background}
        onChange={setBackground}
        onUpload={file => {
          const problem = precheckImage(file, t);
          if (problem) return setError(problem);
          // The picture is kept at once; it becomes the background with Save.
          void api.uploadScreenBackground?.(screen.id, file).then(setBackground).catch(reason => setError(uploadError(reason, t)));
        }} />
      <Stack direction="row" alignItems="center" gap={1.5} flexWrap="wrap">
        <Typography variant="body2" color="text.secondary">{t('tileStyle')}</Typography>
        <ToggleButtonGroup size="small" exclusive value={tileStyle} aria-label={t('tileStyle')}
          onChange={(_, next: 'frosted' | 'clear' | null) => {
            if (next) setTileStyle(next);
          }}>
          <ToggleButton value="frosted">{t('tileFrosted')}</ToggleButton>
          <ToggleButton value="clear">{t('tileClear')}</ToggleButton>
        </ToggleButtonGroup>
        <Typography variant="caption" color="text.secondary">{t(tileStyle === 'clear' ? 'tileClearHint' : 'tileFrostedHint')}</Typography>
      </Stack>
      <Stack direction="row" alignItems="center" gap={1.5} flexWrap="wrap">
        <Typography variant="body2" color="text.secondary">{t('kiosk')}</Typography>
        <Tooltip title={t('lockedHint')}>
          <FormControlLabel control={<Switch checked={locked} onChange={(_, on) => setLocked(on)} />} label={t('locked')} />
        </Tooltip>
        <Tooltip title={t('nightHint')}>
          <FormControlLabel label={t('night')} control={<Switch checked={!!night}
            onChange={(_, on) => setNight(on ? { from: '22:00', to: '06:00', level: 70 } : null)} />} />
        </Tooltip>
        {night && (
          <>
            <TextField size="small" type="time" label={t('nightFrom')} value={night.from} sx={{ width: 120 }}
              onChange={event => event.target.value && setNight({ ...night, from: event.target.value })} />
            <TextField size="small" type="time" label={t('nightTo')} value={night.to} sx={{ width: 120 }}
              onChange={event => event.target.value && setNight({ ...night, to: event.target.value })} />
            <TextField size="small" select label={t('nightLevel')} value={night.level} sx={{ width: 110 }}
              onChange={event => setNight({ ...night, level: Number(event.target.value) as NightDimming['level'] })}>
              {[50, 70, 85].map(level => <MenuItem key={level} value={level}>{level}%</MenuItem>)}
            </TextField>
          </>
        )}
      </Stack>
      {error && <Alert severity="warning" onClose={() => setError('')}>{error}</Alert>}
      <DndContext sensors={sensors} collisionDetection={pointerWithin} onDragStart={onDragStart}
        onDragMove={event => setCandidate(placeOf(event))} onDragEnd={onDragEnd}
        onDragCancel={() => { setDragged(undefined); setCandidate(undefined); }}>
        <Stack direction={{ xs: 'column', md: 'row' }} gap={2} alignItems="stretch">
          <Card sx={{ width: { md: 260 }, flexShrink: 0, maxHeight: { md: '70vh' }, overflow: 'auto' }}>
            <Typography variant="subtitle1" fontWeight={600} sx={{ px: 2, pt: 1.5 }}>{t('devices')}</Typography>
            <Typography variant="caption" color="text.secondary" sx={{ px: 2, display: 'block' }}>{t('devicesHint')}</Typography>
            <List dense>
              {locations.map(location => [
                <ListSubheader key={`h-${location}`}>{location}</ListSubheader>,
                ...allOptions.filter(option => option.location === location).map(option => (
                  <DeviceItem key={tileKey(option)} option={option} placed={placed.has(tileKey(option))} onAdd={() => add(option)} />
                )),
              ])}
            </List>
          </Card>
          <Box sx={{ flex: 1, minWidth: 0, height: { xs: '60vh', md: '70vh' }, borderRadius: 3, overflow: 'hidden' }}>
            <ScreenBoard type={screen.type} background={sourceOf(api, background)} tileStyle={tileStyle} label={t('boardLabel', { name: screen.name })}
              overlay={cells}
              items={tiles.map(tile => {
                const option = byKey.get(tileKey(tile));
                return {
                  key: tileKey(tile), col: tile.col, row: tile.row, size: tile.size,
                  node: (
                    <PlacedTile tile={tile} name={nameOf(tile)} node={renderTile(tile, true)} sizes={option?.sizes ?? [tile.size]}
                      live={option?.camera ? { full: liveCount >= liveLimit, limit: liveLimit,
                        onToggle: () => save(tiles.map(other => (tileKey(other) === tileKey(tile) ? { ...other, live: !other.live } : other))) } : undefined}
                      onRemove={() => save(tiles.filter(other => tileKey(other) !== tileKey(tile)))}
                      onMove={([dx, dy]) => {
                        const moved = { ...tile, col: tile.col + dx, row: tile.row + dy };
                        if (tileFits(screen.type, tiles, moved, tileKey(tile))) save(tiles.map(other => (tileKey(other) === tileKey(tile) ? moved : other)));
                      }}
                      onSize={size => {
                        const resized = { ...tile, size };
                        if (tileFits(screen.type, tiles, resized, tileKey(tile))) {
                          save(tiles.map(other => (tileKey(other) === tileKey(tile) ? resized : other)));
                        } else setError(t('occupied'));
                      }} />
                  ),
                };
              })} />
          </Box>
        </Stack>
        <DragOverlay dropAnimation={null}>
          {dragged && <Chip color="primary" label={dragged.name} sx={{ boxShadow: 6, cursor: 'grabbing' }} />}
        </DragOverlay>
      </DndContext>
      <Snackbar open={!!notice} autoHideDuration={2500} onClose={() => setNotice('')} message={notice}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }} />
      <Dialog open={leaving} onClose={() => setLeaving(false)}>
        <DialogTitle>{t('discardTitle')}</DialogTitle>
        <DialogContent><DialogContentText>{t('discardText')}</DialogContentText></DialogContent>
        <DialogActions>
          <Button onClick={() => setLeaving(false)}>{t('cancel')}</Button>
          <Button color="warning" onClick={() => { setLeaving(false); onBack(); }}>{t('discard')}</Button>
          <Button variant="contained" disabled={saving} onClick={async () => { const ok = await commit(); setLeaving(false); if (ok) onBack(); }}>{t('save')}</Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
