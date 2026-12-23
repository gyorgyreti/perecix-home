import { defineConfig } from 'vite';

export default defineConfig({
  server: { host: '127.0.0.1', port: 5174, strictPort: true },
  // One React (and MUI/emotion) instance even if a path is seen with different drive-letter case on Windows.
  resolve: { dedupe: ['react', 'react-dom', '@mui/material', '@emotion/react', '@emotion/styled'] },
  build: { outDir: 'dist', emptyOutDir: true },
});
