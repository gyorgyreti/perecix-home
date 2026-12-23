import { defineConfig, type ProxyOptions } from 'vite';

function proxyToCentral(target: string, websocket = false): ProxyOptions {
  return {
    target,
    changeOrigin: true,
    ws: websocket,
    configure(proxy) {
      proxy.on('proxyReq', request => request.setHeader('Origin', 'http://127.0.0.1:8795'));
      proxy.on('proxyReqWs', request => request.setHeader('Origin', 'http://127.0.0.1:8795'));
    },
  };
}

export default defineConfig({
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': proxyToCentral('http://127.0.0.1:8795'),
      '/browser': proxyToCentral('ws://127.0.0.1:8797', true),
    },
  },
  // One React (and MUI/emotion) instance even if a path is seen with different drive-letter case on Windows.
  resolve: { dedupe: ['react', 'react-dom', '@mui/material', '@emotion/react', '@emotion/styled'] },
  build: { outDir: 'dist', emptyOutDir: true },
});
