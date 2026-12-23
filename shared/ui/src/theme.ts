import { alpha, createTheme, type Theme } from '@mui/material/styles';
import type {} from '@mui/material/themeCssVarsAugmentation';

type Tone = 'primary' | 'secondary' | 'error' | 'warning' | 'info' | 'success';
/** A colour of the active scheme, see-through (works in light and dark: the CSS variables, not the light values). */
export const tint = (theme: Theme, tone: Tone, opacity: number) =>
  theme.vars ? `rgba(${theme.vars.palette[tone].mainChannel} / ${opacity})` : alpha(theme.palette[tone].main, opacity);
/** The text colour of the active scheme, see-through (soft surfaces, tracks). */
export const ink = (theme: Theme, opacity: number) =>
  theme.vars ? `rgba(${theme.vars.palette.text.primaryChannel} / ${opacity})` : alpha(theme.palette.text.primary, opacity);
const v = (theme: Theme) => theme.vars?.palette ?? theme.palette;

// Dark first (the app opens dark unless the user picks light or the system's). The colours are those of every Perecix
// app (the perecix repository's README, "Colours of the app interfaces"): sage green for buttons and selections, the
// logo's green only for "all is well"; no gradients. MUI stores the user's choice.
const SAGE = '#4E7364';
const SAGE_LIGHT = '#7FA997';

const font = '"Inter", "SF Pro Display", -apple-system, BlinkMacSystemFont, "Segoe UI Variable Display", "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';

export const georgeHomeTheme = createTheme({
  cssVariables: { colorSchemeSelector: 'data' },
  colorSchemes: {
    light: {
      palette: {
        primary: { main: SAGE, light: SAGE_LIGHT, dark: '#436557', contrastText: '#FFFFFF' },
        secondary: { main: '#c9741f' },
        warning: { main: '#d18a1d' },
        error: { main: '#d64545' },
        success: { main: '#178A5B' },
        info: { main: '#2f7fd6' },
        background: { default: '#F6F6F4', paper: '#FFFFFF' },
        text: { primary: '#26282B', secondary: 'rgba(38, 40, 43, 0.68)' },
        divider: '#E6E6E3',
      },
    },
    dark: {
      palette: {
        primary: { main: SAGE_LIGHT, light: '#A9CDBE', dark: '#3F5E52', contrastText: '#17191C' },
        secondary: { main: '#f5b25c' },
        warning: { main: '#f5b041' },
        error: { main: '#ff6b6b' },
        success: { main: '#3CCB8B' },
        info: { main: '#60a5fa' },
        background: { default: '#17191C', paper: '#1F2226' },
        text: { primary: '#F2F2EF', secondary: 'rgba(242, 242, 239, 0.66)' },
        divider: '#2C3036',
      },
    },
  },
  shape: { borderRadius: 14 },
  typography: {
    fontFamily: font,
    h4: { fontWeight: 700, letterSpacing: '-0.02em' },
    h5: { fontWeight: 700, letterSpacing: '-0.015em' },
    h6: { fontWeight: 650, letterSpacing: '-0.01em' },
    subtitle1: { fontWeight: 600 },
    subtitle2: { fontWeight: 600 },
    overline: { fontSize: '0.6875rem', fontWeight: 600, letterSpacing: '0.08em', lineHeight: 2 },
    button: { textTransform: 'none', fontWeight: 600, letterSpacing: 0 },
  },
  components: {
    MuiCssBaseline: {
      styleOverrides: {
        '::selection': { backgroundColor: alpha(SAGE_LIGHT, 0.35) },
      },
    },
    MuiCard: {
      defaultProps: { elevation: 0 },
      styleOverrides: {
        root: ({ theme }) => ({
          borderRadius: 20,
          border: `1px solid ${theme.vars?.palette.divider ?? theme.palette.divider}`,
          boxShadow: '0 1px 2px rgba(38, 40, 43, 0.04)',
          ...theme.applyStyles('dark', {
            backgroundImage: 'none',
            boxShadow: '0 10px 30px -18px rgba(0,0,0,0.8)',
          }),
        }),
      },
    },
    MuiPaper: {
      styleOverrides: {
        // Menus and dialogs: the same layered surface as the cards.
        root: ({ theme }) => theme.applyStyles('dark', { backgroundImage: 'none' }),
      },
    },
    MuiDialog: {
      styleOverrides: {
        paper: ({ theme }) => ({
          borderRadius: 22,
          ...theme.applyStyles('dark', { backgroundColor: '#22252A', border: '1px solid #33373D' }),
        }),
      },
    },
    MuiMenu: {
      styleOverrides: {
        paper: ({ theme }) => ({
          borderRadius: 14,
          ...theme.applyStyles('dark', { backgroundColor: '#22252A', border: '1px solid #33373D' }),
        }),
      },
    },
    MuiButton: {
      defaultProps: { disableElevation: true },
      styleOverrides: {
        root: ({ theme }) => ({
          borderRadius: 12,
          paddingInline: 16,
          // A disabled button still reads as a button (MUI's default grey is barely visible on white).
          '&.Mui-disabled': { color: v(theme).text.secondary, opacity: 0.75 },
          '&.Mui-disabled.MuiButton-contained': { backgroundColor: v(theme).action.disabledBackground },
          '&.Mui-disabled.MuiButton-outlined': { borderColor: v(theme).divider },
        }),
        sizeSmall: { borderRadius: 10, paddingInline: 12 },
        outlined: ({ theme }) => ({
          borderColor: tint(theme, 'primary', 0.35),
          '&:hover': { borderColor: v(theme).primary.main, backgroundColor: tint(theme, 'primary', 0.08) },
        }),
        containedPrimary: ({ theme }) => theme.applyStyles('dark', { color: '#E8F2ED', backgroundColor: '#3F5E52', '&:hover': { backgroundColor: '#4A6D5F' } }),
      },
    },
    MuiIconButton: {
      styleOverrides: { root: { borderRadius: 12 } },
    },
    MuiChip: {
      styleOverrides: {
        root: { borderRadius: 10, fontWeight: 500 },
        sizeSmall: { borderRadius: 8 },
      },
    },
    MuiSwitch: {
      // A modern on/off: a pill track and a round knob that slides, the accent when on.
      styleOverrides: {
        root: { width: 50, height: 30, padding: 0, margin: 4, overflow: 'visible' },
        switchBase: ({ theme }) => ({
          padding: 3,
          '&.Mui-checked': {
            transform: 'translateX(20px)',
            color: '#fff',
            '& + .MuiSwitch-track': { backgroundColor: v(theme).primary.main, opacity: 1, border: 0 },
          },
          '&.Mui-disabled + .MuiSwitch-track': { opacity: 0.35 },
          '&.Mui-disabled .MuiSwitch-thumb': { opacity: 0.8 },
          '&.Mui-focusVisible .MuiSwitch-thumb': { outline: `3px solid ${tint(theme, 'primary', 0.5)}` },
        }),
        thumb: { width: 24, height: 24, boxShadow: '0 2px 6px rgba(0,0,0,0.35)', backgroundColor: '#fff' },
        track: ({ theme }) => ({
          borderRadius: 15,
          opacity: 1,
          backgroundColor: ink(theme, 0.16),
          transition: 'background-color 180ms',
        }),
        sizeSmall: {
          width: 40, height: 24, margin: '2px 4px',  // in a tile's rows: two of them fit under a summary line
          '& .MuiSwitch-switchBase': { padding: 3, '&.Mui-checked': { transform: 'translateX(16px)' } },
          '& .MuiSwitch-thumb': { width: 18, height: 18 },
        },
      },
    },
    MuiToggleButtonGroup: {
      // A segmented control: the options on one soft pill, the chosen one lifted in the accent.
      styleOverrides: {
        root: ({ theme }) => ({
          backgroundColor: ink(theme, 0.06),
          borderRadius: 12,
          padding: 3,
          gap: 2,
        }),
        grouped: {
          border: 0,
          borderRadius: '9px !important',
          margin: 0,
        },
      },
    },
    MuiToggleButton: {
      styleOverrides: {
        root: ({ theme }) => ({
          border: 0,
          color: v(theme).text.secondary,
          fontWeight: 600,
          paddingInline: 12,
          transition: 'background-color 150ms, color 150ms',
          '&:hover': { backgroundColor: ink(theme, 0.06) },
          '&.Mui-selected, &.Mui-selected:hover': {
            color: '#3A5A4D',
            backgroundColor: '#DFEAE4',
          },
          ...theme.applyStyles('dark', {
            '&.Mui-selected, &.Mui-selected:hover': { color: '#A9CDBE', backgroundColor: '#2B3D36' },
          }),
        }),
        sizeSmall: { padding: '5px 12px', fontSize: '0.8125rem' },
      },
    },
    MuiSlider: {
      styleOverrides: {
        // Only the horizontal one gets the thicker track: a vertical slider takes its height from its box.
        root: { '&.MuiSlider-horizontal': { height: 6, paddingBlock: 14 }, '&.MuiSlider-vertical': { width: 6, paddingInline: 14 } },
        rail: ({ theme }) => ({ opacity: 1, backgroundColor: ink(theme, 0.12) }),
        track: { border: 0 },
        thumb: ({ theme }) => ({
          width: 18, height: 18, backgroundColor: '#fff',
          boxShadow: `0 0 0 4px ${tint(theme, 'primary', 0.25)}, 0 2px 6px rgba(0,0,0,0.4)`,
          '&:hover, &.Mui-focusVisible': { boxShadow: `0 0 0 7px ${tint(theme, 'primary', 0.25)}, 0 2px 6px rgba(0,0,0,0.4)` },
        }),
        sizeSmall: { '&.MuiSlider-horizontal': { height: 5 } },
      },
    },
    MuiOutlinedInput: {
      styleOverrides: {
        root: ({ theme }) => ({
          borderRadius: 12,
          backgroundColor: ink(theme, 0.03),
          '& .MuiOutlinedInput-notchedOutline': { borderColor: ink(theme, 0.12) },
          '&:hover .MuiOutlinedInput-notchedOutline': { borderColor: ink(theme, 0.28) },
        }),
      },
    },
    MuiAlert: {
      styleOverrides: {
        root: { borderRadius: 14, alignItems: 'center' },
        standardInfo: ({ theme }) => theme.applyStyles('dark', { backgroundColor: alpha('#60a5fa', 0.1), color: '#cfe2fb', border: `1px solid ${alpha('#60a5fa', 0.18)}` }),
        standardWarning: ({ theme }) => theme.applyStyles('dark', { backgroundColor: alpha('#f5b041', 0.1), color: '#fbe3bb', border: `1px solid ${alpha('#f5b041', 0.2)}` }),
        standardError: ({ theme }) => theme.applyStyles('dark', { backgroundColor: alpha('#ff6b6b', 0.1), color: '#ffd6d6', border: `1px solid ${alpha('#ff6b6b', 0.2)}` }),
        standardSuccess: ({ theme }) => theme.applyStyles('dark', { backgroundColor: alpha('#4ade80', 0.1), color: '#d3f8e0', border: `1px solid ${alpha('#4ade80', 0.2)}` }),
      },
    },
    MuiTab: {
      styleOverrides: { root: { textTransform: 'none', fontWeight: 600, minHeight: 44 } },
    },
    MuiTooltip: {
      defaultProps: { arrow: true },
      styleOverrides: { tooltip: { borderRadius: 8, fontSize: '0.75rem' } },
    },
    MuiDivider: {
      styleOverrides: { root: ({ theme }) => ({ borderColor: theme.vars?.palette.divider ?? theme.palette.divider }) },
    },
  },
});
