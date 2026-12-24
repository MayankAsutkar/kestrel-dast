import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(new URL('../components/product/package.json', import.meta.url));
const { defineConfig } = require('@playwright/test');
const previewDirectory = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../.integration-local/static-preview');

export default defineConfig({
  testDir: '.',
  testMatch: 'static_preview.spec.mjs',
  workers: 1,
  timeout: 60_000,
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:8316',
    channel: process.env.KESTREL_E2E_CHANNEL || 'msedge',
    headless: true,
  },
  webServer: {
    command: `python -m http.server 8316 --bind 127.0.0.1 --directory "${previewDirectory}"`,
    url: 'http://127.0.0.1:8316/index.html',
    reuseExistingServer: false,
    timeout: 30_000,
  },
});
