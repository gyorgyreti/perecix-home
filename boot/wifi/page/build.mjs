// The two pages of the machine itself, each as one file (dist/index.html): a phone on the Pi's own Wi-Fi can load nothing
// else, and the boot drive has to work without internet.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { build } from 'esbuild';

for (const [name, folder] of [['wifi setup', '.'], ['boot drive', '../../drive/page']]) {
  const { outputFiles: [script] } = await build({
    entryPoints: [`${folder}/main.ts`], bundle: true, minify: true, write: false, format: 'iife', target: ['safari14', 'chrome87'], legalComments: 'inline',
  });
  const page = readFileSync('index.html', 'utf8').replace('<script></script>', () => `<script>${script.text.replaceAll('</script', '<\\/script')}</script>`);
  mkdirSync(`${folder}/dist`, { recursive: true });
  writeFileSync(`${folder}/dist/index.html`, page);
  console.log(`${name} page: ${Math.round(page.length / 1024)} KB`);
}
// The same sealing for the tests (tests/test_wifi_setup.py runs it with Node).
await build({ entryPoints: ['seal.ts'], bundle: true, format: 'esm', outfile: 'dist/seal.mjs', target: 'node18' });
