/**
 * A Screen as it is shown: its background over the whole area, the board of the Screen's type (its aspect kept)
 * centred on it, and the tiles on the board's grid as glass panes. The board is laid out at a fixed "virtual" size
 * (cells as wide as the dashboard's) and scaled to the area as a whole, so a widget looks the same on a phone, a
 * tablet or a TV – only bigger or smaller. No scrolling, no reflow.
 */
import LockOutlined from '@mui/icons-material/LockOutlined';
import { alpha, Box, Typography } from '@mui/material';
import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { measureTone } from './backgrounds';
import { SCREEN_SPANS, SCREEN_TYPES, type ScreenTypeId } from './screenTypes';
import type { WidgetSize } from '../types';

// The smallest cell a widget is made for (the dashboard's cells are at least 180 wide and 136 high), with a
// little room to spare: no widget's content is cut on a Screen.
const MIN_CELL_WIDTH = 184;
const MIN_CELL_HEIGHT = 142;
const GAP = 12;
const PADDING = 16;

/** The board's virtual size and its cells for a Screen type: the type's aspect kept, every cell at least the
 * smallest a widget is made for (the board is then scaled to the display as a whole). */
export function boardGeometry(type: ScreenTypeId) {
  const { aspect, cols, rows } = SCREEN_TYPES[type];
  const ratio = aspect[0] / aspect[1];
  const extraWidth = (cols - 1) * GAP + 2 * PADDING;
  const extraHeight = (rows - 1) * GAP + 2 * PADDING;
  // The cell height that makes the cells exactly as wide as the minimum, or the minimum height if that is more.
  const cellHeight = Math.max(MIN_CELL_HEIGHT, ((MIN_CELL_WIDTH * cols + extraWidth) / ratio - extraHeight) / rows);
  const height = rows * cellHeight + extraHeight;
  const width = height * ratio;
  return { width, height, cols, rows, cellHeight, cellWidth: (width - extraWidth) / cols };
}

/** How a Screen's tiles look: frosted glass (a strong veil) or clear glass (see-through, blurred). */
export type TileStyle = 'frosted' | 'clear';

/** Clear glass: little veil, the background shows through blurred. Its colours follow the background's
 * brightness, not the app's theme, so the text stays readable (light text on a dark picture, dark on a light one). */
export function clearGlassSx(tone: 'light' | 'dark') {
  return {
    ...glassTileSx,
    bgcolor: tone === 'dark' ? 'rgba(12, 16, 18, 0.26)' : 'rgba(255, 255, 255, 0.30)',
    backdropFilter: 'blur(22px) saturate(160%)',
    WebkitBackdropFilter: 'blur(22px) saturate(160%)',
    border: `1px solid ${tone === 'dark' ? 'rgba(255, 255, 255, 0.22)' : 'rgba(255, 255, 255, 0.65)'}`,
    boxShadow: '0 10px 30px -14px rgba(0, 0, 0, 0.45)',
  } as const;
}

const BoardLook = createContext<{ style: TileStyle; tone: 'light' | 'dark' }>({ style: 'frosted', tone: 'dark' });

/** A tile's glass, as its Screen says (frosted or clear); clear glass sets its own light or dark scheme. */
export function GlassTile({ children, sx }: { children: ReactNode; sx?: object }) {
  const { style, tone } = useContext(BoardLook);
  if (style === 'clear') {
    // The colour scheme of this subtree only (MUI's CSS variables follow the nearest data-light / data-dark).
    return <Box {...{ [`data-${tone}`]: '' }} sx={{ ...clearGlassSx(tone), color: 'text.primary', ...sx }}>{children}</Box>;
  }
  return <Box sx={{ ...glassTileSx, ...sx }}>{children}</Box>;
}

/** Frosted glass for a tile: the theme's paper, mostly opaque, blurred background behind it. The veil is strong
 * enough that the text's contrast does not depend on the picture behind. */
export const glassTileSx = {
  height: '100%',
  borderRadius: '18px',
  overflow: 'hidden',
  backdropFilter: 'blur(18px) saturate(140%)',
  WebkitBackdropFilter: 'blur(18px) saturate(140%)',
  bgcolor: (theme: { palette: { background: { paper: string } } }) => alpha(theme.palette.background.paper, 0.72),
  border: '1px solid rgba(255, 255, 255, 0.45)',
  boxShadow: '0 12px 32px -12px rgba(0, 0, 0, 0.35)',
  // The widget's own card becomes see-through: the glass is its surface.
  '& > .MuiCard-root': { bgcolor: 'transparent', border: 'none', boxShadow: 'none', borderRadius: '18px' },
} as const;

export interface BoardItem {
  key: string;
  col: number;
  row: number;
  size: WidgetSize;
  node: ReactNode;
}

export function ScreenBoard({ type, background, items, overlay, label, tileStyle = 'frosted' }: {
  type: ScreenTypeId;
  /** The background picture's address (see screenBackgroundSource). */
  background: string;
  tileStyle?: TileStyle;
  items: BoardItem[];
  /** Drawn on the grid below the tiles (the editor's drop cells). */
  overlay?: ReactNode;
  label?: string;
}) {
  const area = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(0);
  const geometry = boardGeometry(type);
  const [tone, setTone] = useState<'light' | 'dark'>('dark');
  useEffect(() => {
    if (tileStyle !== 'clear') return undefined;
    let current = true;
    void measureTone(background).then(measured => { if (current && measured) setTone(measured); });
    return () => { current = false; };
  }, [background, tileStyle]);
  useLayoutEffect(() => {
    const element = area.current;
    if (!element) return undefined;
    const fit = () => setScale(Math.min(element.clientWidth / geometry.width, element.clientHeight / geometry.height));
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(element);
    return () => observer.disconnect();
  }, [geometry.width, geometry.height]);
  return (
    <Box ref={area} role="region" aria-label={label}
      sx={{ position: 'relative', width: '100%', height: '100%', overflow: 'hidden',
        backgroundImage: `url("${background}")`, backgroundSize: 'cover', backgroundPosition: 'center', bgcolor: '#20262b' }}>
      <Box sx={{
        position: 'absolute', left: '50%', top: '50%', width: geometry.width, height: geometry.height,
        transform: `translate(-50%, -50%) scale(${scale})`, visibility: scale ? 'visible' : 'hidden',
        display: 'grid', p: `${PADDING}px`, gap: `${GAP}px`,
        gridTemplateColumns: `repeat(${geometry.cols}, ${geometry.cellWidth}px)`,
        gridTemplateRows: `repeat(${geometry.rows}, ${geometry.cellHeight}px)`,
      }}>
        {overlay}
        <BoardLook.Provider value={{ style: tileStyle, tone }}>
        {items.map(item => {
          const [width, height] = SCREEN_SPANS[item.size];
          return (
            <Box key={item.key} sx={{ gridColumn: `${item.col + 1} / span ${width}`, gridRow: `${item.row + 1} / span ${height}`,
              minWidth: 0, minHeight: 0, zIndex: 1 }}>
              {item.node}
            </Box>
          );
        })}
        </BoardLook.Provider>
      </Box>
    </Box>
  );
}

/** A tile whose device the user may not see (any more): it shows nothing of it. */
export function NoAccessTile({ text }: { text: string }) {
  return (
    <GlassTile sx={{ display: 'grid', placeItems: 'center', p: 2, textAlign: 'center' }}>
      <Box>
        <LockOutlined sx={{ color: 'text.secondary', mb: 0.5 }} />
        <Typography variant="body2" color="text.secondary">{text}</Typography>
      </Box>
    </GlassTile>
  );
}
