// E2E: real browser -> product server -> fixture controller (all local, labelled fixture).
// Uses the locally installed Microsoft Edge (channel "msedge"); no browser download.
import { defineConfig } from '@playwright/test';

const PY = process.env.KESTREL_E2E_PYTHON || (process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python');
export const E2E_TOKEN = 'e2e-operator-token-not-a-secret';
export const E2E_DEPLOYER = 'e2e-deployer-token-not-a-secret';
function configuredPort(name, fallback) {
  const raw = process.env[name];
  if (!raw) return fallback;
  const value = Number(raw);
  if (!Number.isInteger(value) || value < 1 || value > 65535) throw new Error(`${name} must be a valid TCP port`);
  return value;
}
export const FIXTURE_PORT = configuredPort('KESTREL_E2E_FIXTURE_PORT', 8296);
const PRODUCT_PORT = configuredPort('KESTREL_E2E_PRODUCT_PORT', 8306);

export default defineConfig({
  testDir: 'tests/e2e',
  workers: 1,
  fullyParallel: false,
  timeout: 60_000,
  reporter: [['list']],
  use: {
    baseURL: `http://127.0.0.1:${PRODUCT_PORT}`,
    channel: process.env.KESTREL_E2E_CHANNEL || 'msedge',
    headless: true,
    trace: 'off',
  },
  webServer: [
    {
      command: `"${PY}" -m fixtures.controller.fixture_controller`,
      url: `http://127.0.0.1:${FIXTURE_PORT}/v1/health`,
      reuseExistingServer: false,
      timeout: 30_000,
      env: {
        KESTREL_FIXTURE_TOKENS: JSON.stringify({
          [E2E_TOKEN]: { identity_ref: 'fx-e2e-operator', roles: ['operator', 'viewer', 'reviewer'] },
          [E2E_DEPLOYER]: { identity_ref: 'fx-e2e-deployer', roles: ['deployer'] },
        }),
        KESTREL_FIXTURE_PORT: String(FIXTURE_PORT),
        KESTREL_FIXTURE_STEP_SECONDS: '0.3',
        KESTREL_FIXTURE_RETEST_OUTCOME: 'fixed',
      },
    },
    {
      command: `"${PY}" -m server.app`,
      url: `http://127.0.0.1:${PRODUCT_PORT}/v1/health`,
      reuseExistingServer: false,
      timeout: 30_000,
      env: {
        KESTREL_MODE: 'standalone',
        KESTREL_PORT: String(PRODUCT_PORT),
        KESTREL_CONTROLLER_URL: `http://127.0.0.1:${FIXTURE_PORT}`,
        KESTREL_REVISION: 'e2e',
      },
    },
  ],
});
