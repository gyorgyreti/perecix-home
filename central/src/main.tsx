import React from 'react';
import { createRoot } from 'react-dom/client';
import { CssBaseline, ThemeProvider } from '@mui/material';
import { georgeHomeTheme } from '@george-home/shared-ui';
import { GeorgeHome } from './components/GeorgeHome';
import { CentralDataSource } from './data/CentralDataSource';
import { followOldAddresses } from './oldAddresses';

const root = document.getElementById('root');
if (!root) throw new Error('Missing React root element');

followOldAddresses();  // before the page reads its address

createRoot(root).render(
  <React.StrictMode>
    <ThemeProvider theme={georgeHomeTheme} defaultMode="dark">
      <CssBaseline />
      <GeorgeHome dataSource={new CentralDataSource()} />
    </ThemeProvider>
  </React.StrictMode>,
);
