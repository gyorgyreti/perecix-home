import { writeFileSync } from 'node:fs';
import { createServer } from 'vite';

const port = Number(process.argv[2]);
const host = '127.0.0.1';
const vite = await createServer({ server: { host, port, strictPort: true, open: false } });
await vite.listen();
const address = vite.httpServer.address();
if (address.address !== host || address.port !== port) process.exit(1);
writeFileSync(process.argv[3], '', { flag: 'wx' });
