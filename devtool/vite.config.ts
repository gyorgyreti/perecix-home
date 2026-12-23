import { copyFileSync, createReadStream, existsSync, mkdirSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig, type Plugin, type ViteDevServer } from 'vite';

/** Pyodide's runtime files, served from our own origin (no CDN): /pyodide/ in dev, dist/pyodide/ in the build. */
const PYODIDE_DIR = fileURLToPath(new URL('../node_modules/pyodide/', import.meta.url));
const PYODIDE_FILES = ['pyodide.asm.mjs', 'pyodide.asm.wasm', 'python_stdlib.zip', 'pyodide-lock.json'];
const TYPES: Record<string, string> = { mjs: 'text/javascript', wasm: 'application/wasm', zip: 'application/zip', json: 'application/json' };

function pyodideFiles(): Plugin {
  return {
    name: 'george-home-pyodide',
    configureServer(server) {
      server.middlewares.use('/pyodide/', (request, response, next) => {
        const name = (request.url ?? '').replace(/^\//, '').split('?')[0];
        if (!PYODIDE_FILES.includes(name)) return next();
        response.setHeader('Content-Type', TYPES[name.split('.').pop() ?? ''] ?? 'application/octet-stream');
        createReadStream(join(PYODIDE_DIR, name)).pipe(response);
      });
    },
    writeBundle(options) {
      const target = join(options.dir ?? 'dist', 'pyodide');
      mkdirSync(target, { recursive: true });
      for (const name of PYODIDE_FILES) {
        if (existsSync(join(PYODIDE_DIR, name))) copyFileSync(join(PYODIDE_DIR, name), join(target, name));
      }
    },
  };
}

/**
 * Live preview of the drivers on the disk (dev server only): /__drivers lists them, /__drivers/<id> gives one
 * folder's files, and a saved file is announced to the browser ("george-home:driver"), which reloads the driver in
 * its Python. The same files as a publish takes (devtool/python/package.py): code, data and notes, no caches.
 */
const DRIVERS_DIR = fileURLToPath(new URL('../drivers/', import.meta.url));
const ALLOWED = ['.py', '.json', '.md'];
const SKIPPED = ['__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', '.vscode', '.idea', '.git', '.DS_Store'];
const DRIVER_ID = /^[a-z][a-z0-9_]{1,31}$/;

function folderFiles(folder: string): Record<string, string> {
  const files: Record<string, string> = {};
  const walk = (directory: string) => {
    for (const name of readdirSync(directory)) {
      if (SKIPPED.includes(name)) continue;
      const path = join(directory, name);
      if (statSync(path).isDirectory()) walk(path);
      else if (ALLOWED.some(suffix => name.endsWith(suffix))) files[relative(folder, path).split(sep).join('/')] = readFileSync(path, 'utf-8');
    }
  };
  walk(folder);
  return files;
}

function driverOf(file: string): string | null {
  const inside = relative(DRIVERS_DIR, file).split(sep);
  if (inside.length < 2 || inside[0].startsWith('..') || inside.some(part => SKIPPED.includes(part))) return null;
  return inside[0];
}

function liveDrivers(): Plugin {
  const json = (response: import('node:http').ServerResponse, status: number, body: unknown) => {
    response.statusCode = status;
    response.setHeader('Content-Type', 'application/json; charset=utf-8');
    response.end(JSON.stringify(body));
  };
  return {
    name: 'george-home-live-drivers',
    apply: 'serve',
    configureServer(server: ViteDevServer) {
      server.watcher.add(DRIVERS_DIR);
      server.watcher.on('all', (_event, file) => {
        const id = driverOf(file);
        if (id) server.ws.send({ type: 'custom', event: 'george-home:driver', data: { id, file: relative(join(DRIVERS_DIR, id), file).split(sep).join('/') } });
      });
      server.middlewares.use('/__drivers', (request, response) => {
        const id = decodeURIComponent((request.url ?? '').replace(/^\//, '').split('?')[0]);
        if (!id) {
          const list = readdirSync(DRIVERS_DIR).filter(name => DRIVER_ID.test(name) && existsSync(join(DRIVERS_DIR, name, 'manifest.json')))
            .map(name => {
              let title = name;
              try { title = JSON.parse(readFileSync(join(DRIVERS_DIR, name, 'manifest.json'), 'utf-8')).name ?? name; } catch { /* shown on its page */ }
              return { id: name, name: title };
            });
          return json(response, 200, list);
        }
        const folder = join(DRIVERS_DIR, id);
        if (!DRIVER_ID.test(id) || !existsSync(folder)) return json(response, 404, { error: 'no such driver' });
        return json(response, 200, { id, folder, files: folderFiles(folder) });
      });
    },
    // A driver's own file is reloaded by the page itself (its Python keeps running): no page reload for it.
    handleHotUpdate({ file }) {
      const id = driverOf(file);
      if (id && id !== '_core') return [];
      return undefined;
    },
  };
}

// The contributor tool runs in the browser only: no central, no proxy.
export default defineConfig({
  base: './',  // it is served from any folder (perecix.hu/home/dev/)
  plugins: [pyodideFiles(), liveDrivers()],
  optimizeDeps: { exclude: ['pyodide'] },
  server: { host: '127.0.0.1', port: 5180, strictPort: true },
  // One React (and MUI/emotion) instance, like the central's build.
  resolve: { dedupe: ['react', 'react-dom', '@mui/material', '@emotion/react', '@emotion/styled'] },
  build: { outDir: 'dist', emptyOutDir: true },
});
