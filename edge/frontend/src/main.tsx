import React from 'react';
import { createRoot } from 'react-dom/client';
import { CssBaseline, ThemeProvider } from '@mui/material';
import { georgeHomeTheme } from '@george-home/shared-ui';
import { EdgePanel } from './components/EdgePanel';

const root = document.getElementById('root');
if (!root) throw new Error('Missing React root element');

createRoot(root).render(
  <React.StrictMode>
    <ThemeProvider theme={georgeHomeTheme}>
      <CssBaseline />
      <EdgePanel />
    </ThemeProvider>
  </React.StrictMode>,
);
