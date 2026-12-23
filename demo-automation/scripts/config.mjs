// Shared paths and settings. Secrets live only in the git-ignored config.local.json.
import { existsSync, mkdirSync, readFileSync, writeFileSync, appendFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export const DEMO_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '..');
export const REPO_DIR = resolve(DEMO_DIR, '..');
export const OUTPUT_DIR = join(DEMO_DIR, 'output');
export const LOG_DIR = join(DEMO_DIR, 'logs');
export const LOCAL_CONFIG = join(DEMO_DIR, 'config.local.json');
export const EDGE_PROFILE = join(DEMO_DIR, '.edge-profile');

export const DEFAULTS = {
  productUrl: 'http://127.0.0.1:8116',
  controllerHealthUrl: 'http://127.0.0.1:8112/health',
  edgePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  obsPath: 'C:\\Program Files\\obs-studio\\bin\\64bit\\obs64.exe',
  cdpPort: 9333,
  obs: { host: '127.0.0.1', port: 4455, profile: 'KestrelDemo', collection: 'KestrelDemo', scene: 'Kestrel Demo', source: 'Kestrel Edge Window' },
  video: { width: 1920, height: 1080, fps: 60 },
  // auto: the automation runs the documented docker-demo.ps1 v2/v3 commands at each checkpoint.
  // manual: it waits (recording continues) until the operator runs them from another terminal.
  transitions: 'auto',
};

export function loadConfig() {
  const local = existsSync(LOCAL_CONFIG) ? JSON.parse(readFileSync(LOCAL_CONFIG, 'utf8')) : {};
  return { ...DEFAULTS, ...local, obs: { ...DEFAULTS.obs, ...(local.obs || {}) }, video: { ...DEFAULTS.video, ...(local.video || {}) } };
}

export function saveLocalConfig(patch) {
  const current = existsSync(LOCAL_CONFIG) ? JSON.parse(readFileSync(LOCAL_CONFIG, 'utf8')) : {};
  writeFileSync(LOCAL_CONFIG, JSON.stringify({ ...current, ...patch }, null, 2));
}

for (const dir of [OUTPUT_DIR, LOG_DIR]) mkdirSync(dir, { recursive: true });

const stamp = new Date().toISOString().replace(/[:.]/g, '-');
export const LOG_FILE = join(LOG_DIR, `run-${stamp}.log`);

export function log(...parts) {
  const line = `[${new Date().toISOString().slice(11, 23)}] ${parts.join(' ')}`;
  console.log(line);
  try { appendFileSync(LOG_FILE, line + '\n'); } catch { /* logging must never break a take */ }
}

export const sleep = (ms) => new Promise(r => setTimeout(r, ms));
