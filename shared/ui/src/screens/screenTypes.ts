/**
 * Screens: the types (aspect and grid) and the tiles' shapes. Kept in step with TYPES and SPANS in screens.py.
 * The cells are about 4:3, like the dashboard's, so a widget looks on a Screen as it does there.
 */
import type { WidgetSize } from '../types';

export type ScreenTypeId = 'tablet_landscape' | 'tablet_portrait' | 'phone' | 'tv';

export interface ScreenType {
  /** Width : height of the whole Screen. */
  aspect: [number, number];
  cols: number;
  rows: number;
}

export const SCREEN_TYPES: Record<ScreenTypeId, ScreenType> = {
  tablet_landscape: { aspect: [3, 2], cols: 6, rows: 5 },
  tablet_portrait: { aspect: [2, 3], cols: 4, rows: 8 },
  phone: { aspect: [9, 19.5], cols: 2, rows: 6 },
  tv: { aspect: [16, 9], cols: 8, rows: 6 },
};

export const SCREEN_TYPE_IDS = Object.keys(SCREEN_TYPES) as ScreenTypeId[];

/** Cells (columns, rows) a widget size takes, as on the dashboard (WIDGET_SPAN). */
export const SCREEN_SPANS: Record<WidgetSize, [number, number]> = { small: [1, 1], medium: [2, 1], large: [2, 2] };

export const BUILTIN_BACKGROUNDS = ['aurora', 'dusk', 'slate'] as const;
export type BuiltinBackground = typeof BUILTIN_BACKGROUNDS[number];

export interface ScreenTile {
  target: string;
  /** A device id, or "<device id>#<channel>" for one channel of it. */
  device_id: string;
  col: number;
  row: number;
  size: WidgetSize;
  /** A camera's tile plays its live video (else a picture now and then); a Screen has at most `live_limit`. */
  live?: boolean;
  /** The user may (still) see this device; a tile without access shows no data. */
  allowed?: boolean;
}

export interface Screen {
  id: string;
  name: string;
  type: ScreenTypeId;
  /** "builtin:<id>" or "image:<id>" (a picture the user uploaded). */
  background: string;
  /** "frosted" glass tiles (the default) or "clear" ones (see-through, blurred). */
  tile_style: 'frosted' | 'clear';
  /** Kiosk mode is left only through the menu of a long press (no exit button on a touch). */
  locked: boolean;
  /** Dimmed between `from` and `to` (local time, may span midnight) by `level` %; null: never. */
  night: NightDimming | null;
  /** How many live video tiles a Screen may have (an admin's setting). */
  live_limit?: number;
  tiles: ScreenTile[];
}

export interface NightDimming {
  from: string;
  to: string;
  level: 50 | 70 | 85;
}

/** Tiles of the Screen itself (not of a device): a clock with the date. */
export const SCREEN_TARGET = '$screen';
export const SCREEN_ITEMS = ['clock'] as const;

/** Whether the night dimming holds at this moment (local time; a span over midnight too). */
export function inNight(night: NightDimming | null | undefined, now = new Date()) {
  if (!night) return false;
  const minutes = now.getHours() * 60 + now.getMinutes();
  const [from, to] = [night.from, night.to].map(text => Number(text.slice(0, 2)) * 60 + Number(text.slice(3)));
  return from < to ? minutes >= from && minutes < to : minutes >= from || minutes < to;
}

export const tileKey = (tile: Pick<ScreenTile, 'target' | 'device_id'>) => `${tile.target}|${tile.device_id}`;

/** The cells a tile covers. */
export function tileCells(tile: Pick<ScreenTile, 'col' | 'row' | 'size'>) {
  const [width, height] = SCREEN_SPANS[tile.size];
  const cells: string[] = [];
  for (let x = 0; x < width; x += 1) for (let y = 0; y < height; y += 1) cells.push(`${tile.col + x},${tile.row + y}`);
  return cells;
}

/** Whether a tile can stand there: inside the grid and on no other tile (`except`: the tile being moved). */
export function tileFits(type: ScreenTypeId, tiles: ScreenTile[], tile: Pick<ScreenTile, 'col' | 'row' | 'size'>, except?: string) {
  const grid = SCREEN_TYPES[type];
  const [width, height] = SCREEN_SPANS[tile.size];
  if (tile.col < 0 || tile.row < 0 || tile.col + width > grid.cols || tile.row + height > grid.rows) return false;
  const taken = new Set(tiles.filter(other => tileKey(other) !== except).flatMap(tileCells));
  return tileCells(tile).every(cell => !taken.has(cell));
}

/** The first free place for a tile of this size (row by row), or null when the Screen is full. */
export function freePlace(type: ScreenTypeId, tiles: ScreenTile[], size: WidgetSize) {
  const grid = SCREEN_TYPES[type];
  for (let row = 0; row < grid.rows; row += 1) {
    for (let col = 0; col < grid.cols; col += 1) {
      if (tileFits(type, tiles, { col, row, size })) return { col, row };
    }
  }
  return null;
}
