import { Box, Button, ButtonBase, Stack, Typography } from '@mui/material';
import { useRef, type PointerEvent } from 'react';
import { defineMessages, useMessages, type Translate } from '@george-home/shared-ui';
import type { WeekSchedule } from '../data/api';

const DAYS = [0, 1, 2, 3, 4, 5, 6];
const HOURS = Array.from({ length: 24 }, (_, hour) => hour);

const messages = defineMessages({
  hu: {
    title: 'Mikor indulhat',
    always: 'Mindig',
    office: 'Munkaidő (H–P 8–17)',
    clear: 'Törlés',
    hint: 'Egy cella egy óra (pl. 8 = 8:00–9:00). Kattints, vagy húzd végig több cellán; a nap nevére kattintva az egész nap, az órára kattintva az az óra minden napon.',
    empty: 'Jelölj ki legalább egy órát.',
    allDay: '{day}: teljes nap',
    allHour: '{hour}:00–{next}:00 minden nap',
    cell: '{day} {hour}:00–{next}:00',
    d0: 'H', d1: 'K', d2: 'Sze', d3: 'Cs', d4: 'P', d5: 'Szo', d6: 'V',
    l0: 'hétfő', l1: 'kedd', l2: 'szerda', l3: 'csütörtök', l4: 'péntek', l5: 'szombat', l6: 'vasárnap',
  },
  en: {
    title: 'When it may start',
    always: 'Always',
    office: 'Office hours (Mon–Fri 8–17)',
    clear: 'Clear',
    hint: 'A cell is an hour (e.g. 8 = 8:00–9:00). Click, or drag over several cells; click a day’s name for the whole day, an hour for that hour on every day.',
    empty: 'Pick at least one hour.',
    allDay: '{day}: whole day',
    allHour: '{hour}:00–{next}:00 every day',
    cell: '{day} {hour}:00–{next}:00',
    d0: 'Mon', d1: 'Tue', d2: 'Wed', d3: 'Thu', d4: 'Fri', d5: 'Sat', d6: 'Sun',
    l0: 'Monday', l1: 'Tuesday', l2: 'Wednesday', l3: 'Thursday', l4: 'Friday', l5: 'Saturday', l6: 'Sunday',
  },
});
type Key = keyof typeof messages.hu;

/** The schedule as cells: null (no schedule) is the whole of the given days. */
function toCells(value: WeekSchedule | null, days: number[]) {
  const cells = new Set<string>();
  for (const day of DAYS) {
    const hours = value ? value[String(day)] ?? [] : days.includes(day) ? HOURS : [];
    for (const hour of hours) cells.add(`${day}:${hour}`);
  }
  return cells;
}

/** Cells back to {schedule, days}; every hour of every day is "always" (no schedule). */
function fromCells(cells: Set<string>): { schedule: WeekSchedule | null; days: number[] } {
  if (cells.size === 7 * 24) return { schedule: null, days: DAYS };
  const schedule: WeekSchedule = {};
  for (const day of DAYS) {
    const hours = HOURS.filter(hour => cells.has(`${day}:${hour}`));
    if (hours.length) schedule[String(day)] = hours;
  }
  return { schedule, days: DAYS.filter(day => schedule[String(day)]) };
}

/** "Mon, Tue, Thu, Fri 8:00–12:00, 13:00–19:00 · Wed 8:00–13:00": days with the same hours together. */
export function scheduleText(schedule: WeekSchedule, t: Translate<Key>) {
  const ranges = (hours: number[]) => {
    const parts: string[] = [];
    let start = hours[0];
    hours.forEach((hour, index) => {
      if (hours[index + 1] !== hour + 1) {
        parts.push(start === 0 && hour === 23 ? '0:00–24:00' : `${start}:00–${hour + 1}:00`);
        start = hours[index + 1];
      }
    });
    return parts.join(', ');
  };
  const groups = new Map<string, number[]>();
  for (const day of DAYS) {
    const hours = schedule[String(day)];
    if (!hours?.length) continue;
    const key = hours.join(',');
    groups.set(key, [...(groups.get(key) ?? []), day]);
  }
  return [...groups.entries()].map(([key, days]) =>
    `${days.map(day => t(`d${day}` as Key)).join(', ')} ${ranges(key.split(',').map(Number))}`).join(' · ');
}

export function useScheduleText() {
  const t = useMessages(messages);
  return (schedule: WeekSchedule) => scheduleText(schedule, t);
}

/** A 7 × 24 grid of the hours a condition may start the automation in (mixed opening hours). */
export function WeekHoursGrid({ value, days, onChange, error }: {
  value: WeekSchedule | null; days: number[]; onChange: (next: { schedule: WeekSchedule | null; days: number[] }) => void;
  error?: string;
}) {
  const t = useMessages(messages);
  const cells = toCells(value, days);
  // Dragging paints every cell it passes with what the first cell became.
  const painting = useRef<{ on: boolean; cells: Set<string> } | null>(null);

  const commit = (next: Set<string>) => onChange(fromCells(next));
  const cellAt = (x: number, y: number) => (document.elementFromPoint(x, y) as HTMLElement | null)?.closest<HTMLElement>('[data-cell]')?.dataset.cell;

  function down(event: PointerEvent<HTMLDivElement>) {
    const cell = (event.target as HTMLElement).closest<HTMLElement>('[data-cell]')?.dataset.cell;
    if (!cell) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    const next = new Set(cells);
    const on = !next.has(cell);
    if (on) next.add(cell); else next.delete(cell);
    painting.current = { on, cells: next };
    commit(next);
  }
  function move(event: PointerEvent<HTMLDivElement>) {
    const state = painting.current;
    const cell = state && cellAt(event.clientX, event.clientY);
    if (!state || !cell || state.cells.has(cell) === state.on) return;
    if (state.on) state.cells.add(cell); else state.cells.delete(cell);
    commit(new Set(state.cells));
  }
  const up = () => { painting.current = null; };

  const toggleDay = (day: number) => {
    const next = new Set(cells);
    const full = HOURS.every(hour => next.has(`${day}:${hour}`));
    for (const hour of HOURS) if (full) next.delete(`${day}:${hour}`); else next.add(`${day}:${hour}`);
    commit(next);
  };
  const toggleHour = (hour: number) => {
    const next = new Set(cells);
    const full = DAYS.every(day => next.has(`${day}:${hour}`));
    for (const day of DAYS) if (full) next.delete(`${day}:${hour}`); else next.add(`${day}:${hour}`);
    commit(next);
  };
  const keyToggle = (cell: string) => {
    const next = new Set(cells);
    if (next.has(cell)) next.delete(cell); else next.add(cell);
    commit(next);
  };
  const office = () => {
    const next = new Set<string>();
    for (const day of [0, 1, 2, 3, 4]) for (let hour = 8; hour < 17; hour += 1) next.add(`${day}:${hour}`);
    commit(next);
  };

  const columns = '34px repeat(24, minmax(13px, 1fr))';
  return (
    <Box>
      <Stack direction="row" alignItems="center" spacing={1} flexWrap="wrap" useFlexGap mb={1}>
        <Typography variant="body2" color="text.secondary" sx={{ mr: 1 }}>{t('title')}</Typography>
        <Button size="small" variant={cells.size === 7 * 24 ? 'contained' : 'outlined'} onClick={() => onChange({ schedule: null, days: DAYS })}>
          {t('always')}
        </Button>
        <Button size="small" variant="outlined" onClick={office}>{t('office')}</Button>
        <Button size="small" onClick={() => onChange({ schedule: {}, days: [] })}>{t('clear')}</Button>
      </Stack>
      <Box sx={{ overflowX: 'auto', pb: 0.5 }}>
        <Box sx={{ minWidth: 34 + 24 * 13 }}>
          {/* Hour headers: click for that hour on every day. */}
          <Box sx={{ display: 'grid', gridTemplateColumns: columns, gap: '2px', mb: '2px' }}>
            <Box />
            {HOURS.map(hour => (
              <ButtonBase key={hour} onClick={() => toggleHour(hour)} aria-label={t('allHour', { hour, next: hour + 1 })}
                sx={{ fontSize: 10, color: 'text.secondary', borderRadius: 0.5, py: 0.25, '&:hover': { bgcolor: 'action.hover' } }}>
                {hour}
              </ButtonBase>
            ))}
          </Box>
          <Box onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
            sx={{ display: 'grid', gridTemplateColumns: columns, gap: '2px', touchAction: 'none', userSelect: 'none' }}>
            {DAYS.map(day => [
              <ButtonBase key={`d${day}`} onClick={() => toggleDay(day)} aria-label={t('allDay', { day: t(`l${day}` as Key) })}
                sx={{ fontSize: 12, fontWeight: 600, justifyContent: 'flex-start', px: 0.5, borderRadius: 0.5,
                  '&:hover': { bgcolor: 'action.hover' } }}>
                {t(`d${day}` as Key)}
              </ButtonBase>,
              ...HOURS.map(hour => {
                const cell = `${day}:${hour}`;
                const on = cells.has(cell);
                return (
                  <Box key={cell} component="button" type="button" data-cell={cell} aria-pressed={on}
                    aria-label={t('cell', { day: t(`l${day}` as Key), hour, next: hour + 1 })}
                    // Keyboard: Enter/Space (a pointer press is handled above, its click is ignored).
                    onClick={event => { if (event.detail === 0) keyToggle(cell); }}
                    sx={{ height: 22, p: 0, border: 1, borderRadius: 0.5, cursor: 'pointer',
                      borderColor: on ? 'primary.main' : 'divider', bgcolor: on ? 'primary.main' : 'background.paper',
                      opacity: on ? 0.85 : 1, '&:hover': { borderColor: 'primary.main' },
                      '&:focus-visible': { outline: 2, outlineColor: 'primary.main', outlineOffset: 1 } }} />
                );
              }),
            ])}
          </Box>
        </Box>
      </Box>
      <Typography variant="caption" color={error || cells.size === 0 ? 'error' : 'text.secondary'} display="block" mt={0.75}>
        {error ?? (cells.size === 0 ? t('empty') : t('hint'))}
      </Typography>
    </Box>
  );
}
