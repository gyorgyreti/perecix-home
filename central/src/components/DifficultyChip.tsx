/**
 * How hard connecting a device is, told before it is started (the driver's or the model's "difficulty"): easy (it
 * is found, one click), medium (some fiddling, e.g. a key to get), hard (technical, pairing may be tricky). So a
 * user sees which of their devices they can connect themselves, and where to expect trouble, before they begin.
 */
import { Alert, AlertTitle, Box, SvgIcon, Tooltip, useTheme } from '@mui/material';
import { defineMessages, driverDifficulty, useI18n, useMessages, type DifficultyLevel } from '@george-home/shared-ui';

const messages = defineMessages({
  hu: {
    easy: 'Egyszerű', medium: 'Haladó', hard: 'Nehéz',
    easyTitle: 'Egyszerű bekötés', mediumTitle: 'Haladó bekötés: némi ügyeskedést kíván', hardTitle: 'Nehéz bekötés: készülj fel nehézségekre',
    chipLabel: 'Bekötés: {level}. {note}',
  },
  en: {
    easy: 'Easy', medium: 'Advanced', hard: 'Hard',
    easyTitle: 'Easy to connect', mediumTitle: 'Advanced: it needs some fiddling', hardTitle: 'Hard: expect some difficulty',
    chipLabel: 'Connecting: {level}. {note}',
  },
});

const COLORS: Record<DifficultyLevel, 'success' | 'warning' | 'error'> = { easy: 'success', medium: 'warning', hard: 'error' };

/** A gauge: a half circle in three parts (green, orange, red), the needle at the level's part. */
const NEEDLE: Record<DifficultyLevel, number> = { easy: 150, medium: 90, hard: 30 };  // degrees from the right
const PARTS: [DifficultyLevel, number, number][] = [['easy', 180, 120], ['medium', 120, 60], ['hard', 60, 0]];
const CX = 12, CY = 14, R = 9;
const point = (degrees: number, radius = R) => [CX + radius * Math.cos(degrees * Math.PI / 180), CY - radius * Math.sin(degrees * Math.PI / 180)];

function Gauge({ level }: { level: DifficultyLevel }) {
  const theme = useTheme();
  const [nx, ny] = point(NEEDLE[level], R - 2.5);
  return (
    <SvgIcon viewBox="0 0 24 16" sx={{ fontSize: 18, width: '1.4em', height: '0.95em', display: 'block' }}>
      {PARTS.map(([part, from, to]) => {
        const [x1, y1] = point(from - 3);
        const [x2, y2] = point(to + 3);
        return (
          <path key={part} d={`M${x1.toFixed(2)} ${y1.toFixed(2)} A${R} ${R} 0 0 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`} fill="none"
            // Only the level's own part in colour: one colour per icon, the others a quiet grey.
            stroke={part === level ? theme.palette[COLORS[part]].main : theme.palette.action.disabled} strokeWidth={3}
            strokeLinecap="round" opacity={part === level ? 1 : 0.45} />
        );
      })}
      <line x1={CX} y1={CY} x2={nx.toFixed(2)} y2={ny.toFixed(2)} stroke={theme.palette.text.primary} strokeWidth={1.8} strokeLinecap="round" />
      <circle cx={CX} cy={CY} r={1.6} fill={theme.palette.text.primary} />
    </SvgIcon>
  );
}

/** Mountains: one, two or three peaks (how big a hill it is to climb), green, orange, red. */
const PEAKS: Record<DifficultyLevel, string[]> = {
  easy: ['M5 15 L12 4 L19 15 Z'],
  medium: ['M1 15 L8 5 L15 15 Z', 'M9 15 L16 3 L23 15 Z'],
  hard: ['M0.5 15 L6 7 L11.5 15 Z', 'M12.5 15 L18 7 L23.5 15 Z', 'M6 15 L12 2.5 L18 15 Z'],
};

function Mountains({ level }: { level: DifficultyLevel }) {
  const theme = useTheme();
  return (
    <SvgIcon viewBox="0 0 24 16" sx={{ fontSize: 22, width: '1.4em', color: `${COLORS[level]}.main` }}>
      {PEAKS[level].map(path => (
        // A thin line of the background between peaks that overlap, so each shows.
        <path key={path} d={path} fill="currentColor" stroke={theme.palette.background.paper} strokeWidth={1} strokeLinejoin="round" />
      ))}
    </SvgIcon>
  );
}

/** Which picture tells the level (the owner is trying them: "gauge" or "mountains"). */
const ICON: 'gauge' | 'mountains' = 'gauge';

/** The level as an icon (a gauge or mountains: green, orange, red); its name and note on hover. In a list of
 * choices it is decorative (the choice's name stays the model's name). */
export function DifficultyChip({ driver, model, decorative = false, column = false }: {
  driver?: string; model?: string | null; decorative?: boolean;
  /** In its own column of a list (the same place in every row), not after a name. */
  column?: boolean;
}) {
  const t = useMessages(messages);
  const { language } = useI18n();
  const found = driverDifficulty(driver, model, language);
  if (!found) return null;
  return (
    <Tooltip title={`${t(found.level)}: ${found.note}`}>
      <Box component="span" data-difficulty={found.level}
        // Quiet beside the name; fully shown under the pointer (or the keyboard).
        sx={{ display: 'inline-flex', alignItems: 'center', verticalAlign: 'middle', ml: column ? 0 : 1, position: 'relative',
          top: column ? 0 : '-1px', opacity: 0.7, transition: 'opacity 120ms', '&:hover, &:focus-visible': { opacity: 1 } }}
        {...(decorative ? { 'aria-hidden': true } : { role: 'img', 'aria-label': t('chipLabel', { level: t(found.level), note: found.note }) })}>
        {ICON === 'mountains' ? <Mountains level={found.level} /> : <Gauge level={found.level} />}
      </Box>
    </Tooltip>
  );
}

/** At the start of connecting one: what to expect, when it is more than easy. */
export function DifficultyNotice({ driver, model }: { driver?: string; model?: string | null }) {
  const t = useMessages(messages);
  const { language } = useI18n();
  const found = driverDifficulty(driver, model, language);
  if (!found || found.level === 'easy') return null;
  return (
    <Alert severity={found.level === 'hard' ? 'error' : 'warning'} data-testid="difficulty-notice" data-difficulty={found.level}>
      <AlertTitle>{t(`${found.level}Title` as 'mediumTitle')}</AlertTitle>{found.note}
    </Alert>
  );
}
