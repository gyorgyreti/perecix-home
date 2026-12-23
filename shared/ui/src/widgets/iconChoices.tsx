/**
 * Round icon buttons with their names under them: a modern choice instead of drop-down lists and tabs (an air
 * conditioner's modes, a swing's patterns…). One is filled when chosen; `crossed` shows "off" (an automation's
 * "switch it off"); `optional` lets the chosen one be cleared by choosing it again.
 */
import { alpha, Box, ButtonBase, Stack, Tooltip, Typography, useTheme } from '@mui/material';
import type { ReactNode } from 'react';

export type IconChoice = { value: string; icon: ReactNode; label: string; hint?: string; color?: string };

/** One round icon button with its name under it; filled when chosen. `crossed`: shown as "off" (automations). */
export function RoundChoice({ choice, selected, crossed = false, disabled, onClick, size = 44, caption = true }: {
  choice: IconChoice; selected: boolean; crossed?: boolean; disabled: boolean; onClick: () => void; size?: number; caption?: boolean;
}) {
  const theme = useTheme();
  const color = choice.color ?? theme.palette.primary.main;
  return (
    <Tooltip title={choice.hint || (caption ? '' : choice.label)} disableInteractive>
      <span>
        <ButtonBase onClick={onClick} disabled={disabled} aria-pressed={selected} aria-label={choice.label}
          sx={{ flexDirection: 'column', gap: 0.5, borderRadius: 2, p: 0.25, width: caption ? { xs: Math.max(size + 6, 50), sm: Math.max(size + 14, 56) } : size + 4,
            opacity: disabled ? 0.45 : 1, justifyContent: 'flex-start' }}>
          <Box sx={{
            width: size, height: size, borderRadius: '50%', display: 'grid', placeItems: 'center', position: 'relative',
            bgcolor: selected ? color : alpha(theme.palette.text.primary, 0.06),
            color: selected ? theme.palette.getContrastText(color) : crossed ? theme.palette.text.disabled : theme.palette.text.primary,
            border: crossed ? `1.5px dashed ${theme.palette.text.disabled}` : '1.5px solid transparent',
            transition: 'background-color 120ms, color 120ms',
            '&::after': crossed ? { content: '""', position: 'absolute', width: size * 0.75, height: 2, bgcolor: 'currentColor', transform: 'rotate(-45deg)' } : {},
          }}>
            {choice.icon}
          </Box>
          {caption && (
            <Typography variant="caption" sx={{ lineHeight: 1.15, textAlign: 'center', color: selected ? 'text.primary' : 'text.secondary',
              fontWeight: selected ? 600 : 400 }}>
              {choice.label}
            </Typography>
          )}
        </ButtonBase>
      </span>
    </Tooltip>
  );
}

/** A row of round icon buttons, one chosen. `optional`: choosing the chosen one again clears it (null). */
export function IconChoices({ title, choices, value, disabled, onChange, optional = false, size, caption = true }: {
  title?: string; choices: IconChoice[]; value: unknown; disabled: boolean; onChange: (value: string | null) => void;
  optional?: boolean; size?: number; caption?: boolean;
}) {
  if (!choices.length) return null;
  return (
    <Box component="section" aria-label={title}>
      {title && <Typography variant="overline" color="text.secondary" component="h3" sx={{ lineHeight: 2 }}>{title}</Typography>}
      <Stack direction="row" gap={{ xs: 0.25, sm: 0.5 }} flexWrap="wrap" useFlexGap role="group" aria-label={title}>
        {choices.map(choice => (
          <RoundChoice key={choice.value} choice={choice} selected={value === choice.value} disabled={disabled} size={size}
            caption={caption} onClick={() => onChange(optional && value === choice.value ? null : choice.value)} />
        ))}
      </Stack>
    </Box>
  );
}

