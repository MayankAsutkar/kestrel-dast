// Browser check: Mission Control UI -> product BFF -> a real Controller on synthetic data.
// Usage (from components/product, product already running against the Controller):
//   KESTREL_OPERATOR_TOKEN=... KESTREL_VIEWER_TOKEN=... [KESTREL_RUN_REVISION=r1] //     node scripts/real_controller_browser.mjs <screenshot-dir>
// Prints a JSON result list; exit code 1 if any check fails. Uses the local Edge channel.
import { readFileSync } from 'node:fs';
import { chromium } from '@playwright/test';

const outDir = process.argv[2] || 'test-results/real-controller';
const BASE = process.env.KESTREL_PRODUCT_URL || 'http://127.0.0.1:8105';
const OPERATOR = process.env.KESTREL_OPERATOR_TOKEN;
const VIEWER = process.env.KESTREL_VIEWER_TOKEN;
const REVISION = process.env.KESTREL_RUN_REVISION || 'r1';
if (!OPERATOR || !VIEWER) {
  console.error('Set KESTREL_OPERATOR_TOKEN and KESTREL_VIEWER_TOKEN.');
  process.exit(2);
}
const results = [];
const check = (name, ok, detail = '') => { results.push({ name, ok, detail }); };

const browser = await chromium.launch({ channel: 'msedge' });
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
const page = await ctx.newPage();
const pageErrors = [];
page.on('pageerror', (e) => pageErrors.push(String(e)));

await page.goto(BASE);
await page.fill('#tokenInput', OPERATOR);
await page.getByRole('button', { name: 'Sign in' }).click();
await page.locator('#authBox').getByText('Signed in').waitFor();
check('banner states data origin', /STANDALONE FIXTURE — NOT LIVE|INTEGRATED — LIVE CONTROLLER/.test(await page.locator('#originBanner').innerText()));
check('pill shows controller ready', /Controller ready · /.test(await page.locator('#ctlPill').innerText()));

await page.goto(`${BASE}/#/onboarding`);
await page.locator('#authz').check();
await page.getByRole('button', { name: 'Register target metadata' }).click();
await page.getByText(/Controller recorded target|Target registration: unavailable/).waitFor();
await page.fill('#rRevision', REVISION);
await page.getByRole('button', { name: 'Start run' }).click();
const accepted = page.getByText(/Controller accepted run ([0-9a-f-]{36})/);
await accepted.waitFor({ timeout: 20000 });
const runId = (await accepted.innerText()).match(/run ([0-9a-f-]{36})/)[1];
check('run started via UI', !!runId, runId);
await page.getByRole('link', { name: 'Open live scan' }).click();
await page.locator('#content').getByText(/Run is (completed|halted|denied|failed|uncertain)/).waitFor({ timeout: 60000 });
const scanText = await page.locator('#content').innerText();
check('live scan reached terminal state', /Run is completed/.test(scanText), scanText.match(/Run is \w+/)?.[0]);
check('stage track rendered from real events', (await page.locator('.trail .step').count()) >= 2,
  `${await page.locator('.trail .step').count()} stages`);
await page.screenshot({ path: `${outDir}/controller-scan.png`, fullPage: true });

for (const [label, file] of [['Overview', 'overview'], ['Findings', 'findings'], ['Application graph', 'graph'],
  ['API inventory', 'inventory'], ['Warden console', 'warden'], ['Cost console', 'cost']]) {
  await page.locator('#nav').getByRole('link', { name: label }).click();
  await page.waitForTimeout(1200);
  await page.screenshot({ path: `${outDir}/controller-${file}.png`, fullPage: true });
  const t = await page.locator('#content').innerText();
  check(`${label} page loads without failure`, !/Page failed to load/.test(t));
}
await page.locator('#nav').getByRole('link', { name: 'Warden console' }).click();
await page.waitForTimeout(1200);
check('audit integrity shown as reported (not faked valid)', /Integrity: (unknown|valid|invalid)/.test(await page.locator('#content').innerText()),
  (await page.locator('#content').innerText()).match(/Integrity: \w+/)?.[0]);

await page.locator('#nav').getByRole('link', { name: 'Findings' }).click();
await page.locator('.findingCard a').first().click();
await page.getByRole('link', { name: 'Download ticket (Markdown)' }).waitFor();
check('finding detail opens', true);

await page.locator('#nav').getByRole('link', { name: 'Reports' }).click();
const [dl] = await Promise.all([page.waitForEvent('download'),
  page.locator(`a[href="/api/v1/runs/${runId}/report.json"]`).click()]);
const report = JSON.parse(readFileSync(await dl.path(), 'utf8'));
check('report.json downloads with run binding', JSON.stringify(report).includes(runId));
check('report states its mode', /standalone|integrated/i.test(JSON.stringify(report).slice(0, 4000)));

// viewer role in a fresh context
const v = await (await browser.newContext()).newPage();
await v.goto(BASE);
await v.fill('#tokenInput', VIEWER);
await v.getByRole('button', { name: 'Sign in' }).click();
await v.locator('#authBox').getByText('Signed in').waitFor();
await v.goto(`${BASE}/#/onboarding`);
await v.getByRole('button', { name: 'Start run' }).click();
await v.getByText(/Run start: unavailable/).waitFor({ timeout: 15000 });
check('viewer start-run denied in UI', /denied/i.test(await v.locator('#content').innerText()));
await v.screenshot({ path: `${outDir}/controller-viewer-denied.png`, fullPage: true });

check('no browser storage used', (await page.evaluate(() => localStorage.length + sessionStorage.length)) === 0);
check('no page script errors', pageErrors.length === 0, pageErrors.join(' | '));
console.log(JSON.stringify({ runId, results }, null, 1));
await browser.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
