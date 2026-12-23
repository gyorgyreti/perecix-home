import type { StorybookConfig } from '@storybook/react-vite';

const config: StorybookConfig = {
  stories: [
    '../src/**/*.stories.@(ts|tsx)',
    '../../shared/ui/src/**/*.stories.@(ts|tsx)',
    '../../packages/*/src/**/*.stories.@(ts|tsx)',
    '../../edge/frontend/src/**/*.stories.@(ts|tsx)',
  ],
  addons: ['@storybook/addon-essentials'],
  framework: { name: '@storybook/react-vite', options: {} },
};

export default config;
