import { spawnSync } from 'node:child_process';

const workspaces = [
  '@george-home/shared-ui',
  '@george-home/mock-switch',
  '@george-home/android-tv',
  '@george-home/led-strip',
  '@george-home/shelly',
  '@george-home/weather-station',
  '@george-home/central',
  '@george-home/edge-frontend',
  '@george-home/wifi-setup',
];

for (const workspace of workspaces) {
  const result = spawnSync('npm', ['run', 'build', '--workspace', workspace], { stdio: 'inherit', shell: process.platform === 'win32' });
  if (result.status !== 0) process.exit(result.status ?? 1);
}
