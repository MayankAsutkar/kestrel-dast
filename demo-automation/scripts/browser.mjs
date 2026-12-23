// Real, visible Microsoft Edge in full-screen with a dedicated demo profile.
// Playwright attaches over CDP for DOM inspection and readiness checks only; all pointer and
// keyboard input is native OS input (see cursor.mjs). Run directly to open Edge for sign-in.
import { spawn } from 'node:child_process';
import { chromium } from 'playwright-core';
import { EDGE_PROFILE, loadConfig, log, sleep } from './config.mjs';
import { PAGE_INSTRUMENTATION } from './cursor.mjs';
import * as native from './native.mjs';

const cfg = loadConfig();
const CDP = `http://127.0.0.1:${cfg.cdpPort}`;

async function cdpUp() {
  try { return (await fetch(`${CDP}/json/version`, { signal: AbortSignal.timeout(1500) })).ok; } catch { return false; }
}

export async function launchEdge(url) {
  if (await cdpUp()) { log('demo Edge already running'); return; }
  const args = [
    `--remote-debugging-port=${cfg.cdpPort}`, `--user-data-dir=${EDGE_PROFILE}`,
    '--no-first-run', '--no-default-browser-check', '--start-fullscreen', '--hide-crash-restore-bubble',
    '--disable-sync', '--disable-features=Translate,msEdgeSidebarV2,msUndersideButton,EdgeCollections,msImplicitSignin,AutofillServerCommunication',
    '--disable-notifications', url,
  ];
  const child = spawn(cfg.edgePath, args, { detached: true, stdio: 'ignore' });
  child.unref();
  for (let i = 0; i < 60; i++) { if (await cdpUp()) break; await sleep(250); }
  if (!(await cdpUp())) throw new Error('Edge did not expose its local debugging endpoint');
  log('demo Edge launched (full screen, dedicated profile)');
}

export async function connect() {
  const browser = await chromium.connectOverCDP(CDP);
  const context = browser.contexts()[0];
  await context.addInitScript(PAGE_INSTRUMENTATION);
  const pages = context.pages().filter(p => p.url().startsWith(cfg.productUrl));
  const page = pages[0] || context.pages()[0] || await context.newPage();
  // One tab only, so nothing unrelated can appear in the capture.
  for (const extra of context.pages()) if (extra !== page) await extra.close().catch(() => {});
  await page.bringToFront();
  return { browser, context, page };
}

// The top-level Edge window that shows our page (matched on document title).
export async function demoWindow(page) {
  const title = await page.title();
  for (let i = 0; i < 20; i++) {
    const match = native.edgeWindows().find(w => w.title.startsWith(title));
    if (match) return match;
    await sleep(200);
  }
  throw new Error(`No visible Edge window titled "${title}"`);
}

export async function sessionState(page) {
  return page.evaluate(async () => {
    const r = await fetch('/api/session', { credentials: 'same-origin' });
    if (!r.ok) return { authenticated: false };
    const s = (await r.json()).data;
    return { authenticated: !!s.authenticated, method: s.auth_method };
  });
}

if (process.argv[1] && process.argv[1].endsWith('browser.mjs')) {
  await launchEdge(`${cfg.productUrl}/#/login`);
  log('Sign in with Google in the full-screen Edge window (F11 toggles full screen). Then run: npm run demo:check');
}
