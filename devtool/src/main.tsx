import React from 'react';
import { createRoot } from 'react-dom/client';
import { CssBaseline, ThemeProvider } from '@mui/material';
import { georgeHomeTheme } from '@george-home/shared-ui';
import { App } from './App';

const root = document.getElementById('root');
if (!root) throw new Error('Missing React root element');

createRoot(root).render(
  <React.StrictMode>
    <ThemeProvider theme={georgeHomeTheme}>
      <CssBaseline />
      <App />
    </ThemeProvider>
  </React.StrictMode>,
);
