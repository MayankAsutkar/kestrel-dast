// Internal QA inspection (never part of a recording): visits every live-lab page in the demo Edge
// window, records browser errors and rendered state, and saves full-page screenshots for review.
//   node scripts/qa.mjs <label> [--login-viewer] [--routes overview,findings,...]
import { readFileSync, mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { OUTPUT_DIR, REPO_DIR, loadConfig, log, sleep } from './config.mjs';
import { launchEdge, connect } from './browser.mjs';

const cfg = loadConfig();
const label = process.argv[2] || 'qa';
const arg = (name) => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
const ROUTES = (arg('--routes') || 'overview,onboarding,inventory,graph,deployments,scan,replay,findings,warden,cost,reports,retest,evaluation').split(',');
const folder = join(OUTPUT_DIR, 'final-v6', 'qa-screenshots', label);
mkdirSync(folder, { recursive: true });

await launchEdge(`${cfg.productUrl}/#/login`);
const { page, context } = await connect();
const errors = [];
page.on('pageerror', e => errors.push(`pageerror ${page.url()}: ${e.message}`));
page.on('console', m => { if (m.type() === 'error') errors.push(`console ${page.url()}: ${m.text()}`); });
const cdp = await context.newCDPSession(page);
await cdp.send('Network.clearBrowserCache');

if (process.argv.includes('--login-viewer')) {
  // Viewer (read-only) token from the private session file; never printed or typed on screen.
  const active = JSON.parse(readFileSync(join(REPO_DIR, '.live-lab-local', 'docker', 'active.json'), 'utf8')).session;
  const { viewer } = JSON.parse(readFileSync(join(REPO_DIR, '.live-lab-local', 'docker', 'sessions', active, 'operator.json'), 'utf8'));
  await page.goto(`${cfg.productUrl}/#/login`);
  const status = await page.evaluate(async (token) => (await fetch('/api/session', { method: 'POST', credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }) })).status, viewer);
  log(`viewer sign-in: HTTP ${status}`);
}

const results = [];
for (const route of ROUTES) {
  const [path, query] = route.split('?');
  await page.goto(`${cfg.productUrl}/index.html#/${path}${query ? `?${query}` : ''}`);
  await page.waitForFunction(() => document.querySelector('#content h1') && !document.querySelector('#content .spinner'), null, { timeout: 20000 }).catch(() => {});
  await sleep(1200);
  const info = await page.evaluate(() => ({
    h1: document.querySelector('#content h1')?.innerText,
    state: document.querySelector('#content')?.dataset.state,
    latest: document.querySelector('#content')?.dataset.latestRevision,
    notice: document.querySelector('.selNotice')?.innerText?.replace(/\s+/g, ' '),
    failed: /Page failed to load|Live lab unavailable/.test(document.querySelector('#content')?.innerText || ''),
    overflowX: document.documentElement.scrollWidth > innerWidth + 1,
    notRecorded: (document.querySelector('#content')?.innerText.match(/Not recorded/g) || []).length,
    height: document.documentElement.scrollHeight,
  }));
  const file = join(folder, `${String(results.length + 1).padStart(2, '0')}-${path}${query ? '-' + query.replace(/[^a-z0-9]+/gi, '_') : ''}.png`);
  await page.screenshot({ path: file, fullPage: true });
  results.push({ route, ...info, screenshot: file });
  log(`${route.padEnd(16)} h1="${info.h1}" latest=${info.latest} notice="${(info.notice || '').slice(0, 70)}" notRecorded=${info.notRecorded}${info.failed ? ' FAILED' : ''}${info.overflowX ? ' OVERFLOW-X' : ''}`);
}
writeFileSync(join(folder, 'qa.json'), JSON.stringify({ label, at: new Date().toISOString(), results, errors }, null, 2));
log(`errors: ${errors.length ? errors.join(' | ') : 'none'}`);
process.exit(0);
