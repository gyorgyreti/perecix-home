import Box from '@mui/material/Box';

/**
 * The app's name and mark as one logo (the rule of every Perecix app: the perecix repository's README, "Logo and app
 * name"). Every size is in em, so it stays the same at any font size; the colour is the text's, only the dot is green.
 */
export function AppLogo({ size = 20, extra }: { size?: number; extra?: React.ReactNode }) {
  return (
    <Box component="span" translate="no" sx={{ display: 'inline-flex', alignItems: 'baseline', gap: '0.4em', fontSize: size, fontWeight: 700, lineHeight: 1.3, letterSpacing: '-0.01em', color: 'text.primary', whiteSpace: 'nowrap' }}>
      <Box component="svg" viewBox="44 48 108 106" aria-hidden="true" sx={{ height: '1.094em', width: '1.115em', flex: 'none', transform: 'translateY(0.18em)' }}>
        <path d="M52 98L100 56L117 71M64 90V146H136V117" fill="none" stroke="currentColor" strokeWidth="16" strokeLinecap="round" strokeLinejoin="round" />
        <Box component="circle" cx="139" cy="90" r="13" sx={theme => ({ fill: '#1FA971', ...theme.applyStyles('dark', { fill: '#3CCB8B' }) })} />
      </Box>
      <span>Perecix <Box component="span" sx={{ fontWeight: 400 }}>Home{extra && <> · {extra}</>}</Box></span>
    </Box>
  );
}
