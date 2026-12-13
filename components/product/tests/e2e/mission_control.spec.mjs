// End-to-end: the real UI in Edge against the product server and the labelled
// fixture controller. These are fixture-mode tests (STANDALONE FIXTURE — NOT LIVE).
import { expect, test } from '@playwright/test';

import { E2E_TOKEN, FIXTURE_PORT } from '../../playwright.config.mjs';

const fixtureAuth = { headers: { Authorization: `Bearer ${E2E_TOKEN}` } };
const FIXTURE = `http://127.0.0.1:${FIXTURE_PORT}`;
test.describe.configure({ mode: 'serial' });

let dialogs = [];

test.beforeEach(async ({ page }) => {
  dialogs = [];
  page.on('dialog', async (d) => { dialogs.push(d.message()); await d.dismiss(); });
});

async function signIn(page) {
  await page.goto('/');
  await expect(page.locator('#tokenInput')).toHaveAttribute('type', 'password');
  await page.fill('#tokenInput', E2E_TOKEN);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.locator('#authBox')).toContainText('Scoped token session');
}

test('fixture banner, sign-in keeps no credential in the browser', async ({ page }) => {
  await page.goto('/');
  await expect(page.locator('#originBanner')).toContainText('STANDALONE FIXTURE — NOT LIVE');
  await signIn(page);
  const storage = await page.evaluate(() => ({
    local: localStorage.length, session: sessionStorage.length, cookie: document.cookie,
  }));
  expect(storage.local).toBe(0);
  expect(storage.session).toBe(0);
  expect(storage.cookie).not.toContain('kestrel_session'); // HttpOnly
  expect(await page.content()).not.toContain(E2E_TOKEN);
});

test('reading pages never starts work', async ({ page, request }) => {
  await signIn(page);
  const before = await (await request.get(`${FIXTURE}/fixture/state`, fixtureAuth)).json();
  for (const p of ['overview', 'scan', 'graph', 'inventory', 'findings', 'retest', 'warden', 'cost', 'reports']) {
    await page.goto(`/#/${p}?run=fx-run-9999`);
    await page.waitForTimeout(150);
  }
  const after = await (await request.get(`${FIXTURE}/fixture/state`, fixtureAuth)).json();
  expect(after.mutations).toBe(before.mutations);
  expect(after.runs).toBe(before.runs);
});

test('onboarding → run → approval → findings → reports, untrusted text inert', async ({ page }) => {
  await signIn(page);
  await page.goto('/#/onboarding');
  await page.check('#authz');
  await page.getByRole('button', { name: 'Register target metadata' }).click();
  await expect(page.getByText('Controller recorded target lab-1')).toBeVisible();
  await page.getByRole('button', { name: 'Start run' }).click();
  const accepted = page.getByText(/Controller accepted run (fx-run-\d{4})/);
  await expect(accepted).toBeVisible();
  const runId = (await accepted.textContent()).match(/fx-run-\d{4}/)[0];

  await page.getByRole('link', { name: 'Open live scan' }).click();
  await expect(page.locator('#content')).toContainText('awaiting_approval', { timeout: 15_000 });

  await page.goto(`/#/warden?run=${runId}`);
  const approve = page.getByRole('button', { name: 'Approve this digest' });
  await expect(approve).toBeEnabled();
  await approve.click();
  await expect(page.getByText('Warden recorded "approve"')).toBeVisible();

  await page.goto(`/#/scan?run=${runId}`);
  await expect(page.locator('#content')).toContainText('Run is completed', { timeout: 20_000 });

  await page.goto(`/#/deployments?run=${runId}`);
  await expect(page.locator('#content h1')).toContainText('Deployment intelligence');
  await expect(page.locator('#content')).toContainText('Historical snapshot unavailable');
  const recordedEvents = page.getByRole('table', { name: 'Deployment and run event history' });
  await expect(recordedEvents).toBeVisible();
  const inspectEvent = page.getByRole('button', { name: /Inspect event/ }).first();
  if (await inspectEvent.count()) {
    await inspectEvent.click();
    await expect(page.locator('.deployInspector')).toContainText('Recorded event');
  }
  await page.screenshot({ path: 'evidence/screenshots/refinement/deployment-intelligence-fixture.png', fullPage: true });

  await page.goto(`/#/replay?run=${runId}`);
  await expect(page.locator('#content')).toContainText('RECORDED SYNTHETIC REPLAY');
  await expect(page.getByRole('slider', { name: 'Select recorded event' })).toBeEnabled();
  const eventCounter = page.locator('.replayCounter');
  await expect(eventCounter).toContainText('recorded events');
  if (await page.getByRole('button', { name: 'Next event' }).isEnabled()) {
    const beforeReplay = await eventCounter.textContent();
    await page.getByRole('button', { name: 'Next event' }).click();
    await expect(eventCounter).not.toHaveText(beforeReplay);
  }
  await page.getByLabel('Replay speed').selectOption('2');
  await page.getByRole('button', { name: 'Play replay' }).click();
  await expect(page.getByRole('button', { name: 'Pause replay' })).toHaveAttribute('aria-pressed', 'true');
  await page.waitForTimeout(650);
  await page.getByRole('button', { name: 'Pause replay' }).click();
  await expect(page.getByRole('button', { name: 'Play replay' })).toHaveAttribute('aria-pressed', 'false');
  await page.screenshot({ path: 'evidence/screenshots/refinement/mission-replay-fixture.png', fullPage: true });

  await page.goto(`/#/findings?run=${runId}`);
  await expect(page.locator('#content')).toContainText("Quote total mismatch <img src=x onerror=alert('fixture-xss')>");
  await page.getByRole('searchbox', { name: 'Search findings' }).fill('no matching finding');
  await expect(page.locator('#content')).toContainText('No findings in this group.');
  await page.getByRole('searchbox', { name: 'Search findings' }).fill('');
  expect(await page.locator('#content img').count()).toBe(0);
  expect(await page.locator('#content script').count()).toBe(0);
  await expect(page.locator('#content')).not.toContainText('fixture-should-be-redacted');
  await page.screenshot({ path: 'evidence/screenshots/fixture-findings.png', fullPage: true });

  await page.goto(`/#/inventory?run=${runId}`);
  await page.getByRole('searchbox', { name: 'Search endpoint paths' }).fill('no-matching-route');
  await expect(page.locator('#content')).toContainText('No records returned.');
  await page.getByRole('searchbox', { name: 'Search endpoint paths' }).fill('');
  await page.goto(`/#/graph?run=${runId}`);
  await page.getByRole('searchbox', { name: 'Search graph nodes' }).fill('no-matching-node');
  await expect(page.locator('.graphView')).toContainText('No matching nodes.');
  await page.getByRole('searchbox', { name: 'Search graph nodes' }).fill('');
  await page.locator('.graphView g[role="button"]').first().click();
  await expect(page.locator('.graphNodeInspector')).toContainText('Node ID');

  await page.goto(`/#/warden?run=${runId}`);
  await expect(page.locator('#content')).toContainText('Integrity: valid');
  await expect(page.locator('#content')).toContainText('Completeness: unknown');
  await page.screenshot({ path: 'evidence/screenshots/fixture-warden.png', fullPage: true });

  await page.goto(`/#/cost?run=${runId}`);
  await expect(page.locator('#content')).toContainText('Measurement source: fixture');

  await page.goto(`/#/overview?run=${runId}`);
  await expect(page.locator('#content')).toContainText('completed');
  await page.screenshot({ path: 'evidence/screenshots/fixture-overview.png', fullPage: true });

  await page.goto(`/#/reports?run=${runId}`);
  const json = page.locator(`a[href="/api/v1/runs/${runId}/report.json"]`);
  await expect(json).toBeVisible();
  const [download] = await Promise.all([page.waitForEvent('download'), json.click()]);
  expect(download.suggestedFilename()).toBe(`kestrel-report-${runId}.json`);
  expect(dialogs).toEqual([]);
});

test('controller outage shows unavailable and substitutes nothing', async ({ page, request }) => {
  await signIn(page);
  await request.post(`${FIXTURE}/fixture/scenario/unavailable`, fixtureAuth);
  try {
    await page.waitForTimeout(5500); // product health cache is 5 s
    await page.goto('/#/findings?run=fx-run-0001');
    await expect(page.locator('#originBanner')).toContainText('CONTROLLER UNAVAILABLE', { timeout: 20_000 });
    await expect(page.locator('#content')).toContainText('unavailable');
    await expect(page.locator('#content')).not.toContainText('Quote total mismatch');
  } finally {
    await request.post(`${FIXTURE}/fixture/scenario/valid`, fixtureAuth);
  }
});
