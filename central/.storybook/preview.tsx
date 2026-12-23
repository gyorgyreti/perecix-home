import type { Preview } from '@storybook/react';
import { CssBaseline, ThemeProvider, useColorScheme } from '@mui/material';
import { useEffect, type ReactNode } from 'react';
import { georgeHomeTheme, I18nProvider } from '@george-home/shared-ui';

/** Follows the toolbar's theme choice (light / dark). */
function Scheme({ mode, children }: { mode: 'light' | 'dark'; children: ReactNode }) {
  const { setMode } = useColorScheme();
  useEffect(() => setMode(mode), [mode, setMode]);
  return <>{children}</>;
}

const preview: Preview = {
  globalTypes: {
    theme: { description: 'Téma', toolbar: { title: 'Téma', icon: 'mirror', items: [
      { value: 'light', title: 'Világos' }, { value: 'dark', title: 'Sötét' }], dynamicTitle: true } },
    language: { description: 'Nyelv', toolbar: { title: 'Nyelv', icon: 'globe', items: [
      { value: 'hu', title: 'Magyar' }, { value: 'en', title: 'English' }], dynamicTitle: true } },
  },
  initialGlobals: { theme: 'light', language: 'hu' },
  decorators: [
    (Story, context) => (
      <ThemeProvider theme={georgeHomeTheme}>
        <CssBaseline />
        <Scheme mode={context.globals.theme === 'dark' ? 'dark' : 'light'}>
          <I18nProvider language={context.globals.language === 'en' ? 'en' : 'hu'} onLanguageChange={() => undefined}>
            <Story />
          </I18nProvider>
        </Scheme>
      </ThemeProvider>
    ),
  ],
};

export default preview;
