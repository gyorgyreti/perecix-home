/** Small helpers for the documentation pages: text in both languages, sections with anchors, code blocks. */
import { Box, Typography } from '@mui/material';
import type { ReactNode } from 'react';
import { useI18n, type Localized } from '@george-home/shared-ui';

export type Both = Localized;

/** The text in the current language. */
export function useText() {
  const { language } = useI18n();
  return (text: Both) => text[language] ?? text.hu;
}

export function T({ hu, en }: Both) {
  const pick = useText();
  return <>{pick({ hu, en })}</>;
}

export function Section({ id, title, children }: { id: string; title: Both; children: ReactNode }) {
  const pick = useText();
  return (
    <Box component="section" id={id} sx={{ scrollMarginTop: 80, mb: 5 }}>
      <Typography variant="h5" component="h2" mb={1.5}>{pick(title)}</Typography>
      {children}
    </Box>
  );
}

export function P({ children }: { children: ReactNode }) {
  return <Typography component="p" color="text.secondary" mb={1.5} sx={{ maxWidth: 760, lineHeight: 1.65 }}>{children}</Typography>;
}

export function Code({ children }: { children: ReactNode }) {
  return <Box component="code" sx={{ fontFamily: 'monospace', fontSize: '0.9em', px: 0.5, borderRadius: 0.5, bgcolor: 'action.hover' }}>{children}</Box>;
}

export function Block({ children }: { children: string }) {
  return (
    <Box component="pre" sx={{ m: 0, mb: 2, p: 1.5, fontSize: 12.5, borderRadius: 1, bgcolor: 'action.hover', overflow: 'auto', maxWidth: 760 }}>
      {children}
    </Box>
  );
}
