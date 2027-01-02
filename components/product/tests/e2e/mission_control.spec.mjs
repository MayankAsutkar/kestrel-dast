// End-to-end: the real UI in Edge against the product server and the labelled
// fixture controller. These are fixture-mode tests (STANDALONE FIXTURE — NOT LIVE).
import { expect, test } from '@playwright/test';

import { E2E_DEPLOYER, E2E_TOKEN, FIXTURE_PORT } from '../../playwright.config.mjs';

const fixtureAuth = { headers: { Authorization: `Bearer ${E2E_TOKEN}` } };
const FIXTURE = `http://127.0.0.1:${FIXTURE_PORT}`;
test.describe.configure({ mode: 'serial' });

let dialogs = [];

test.beforeEach(async ({ page }) => {
  dialogs = [];
  page.on('dialog', async (d) => {
    dialogs.push(d.message());
    await d.dismiss();
  });
});

async function signIn(page) {
  await page.goto('/#/login');
  await expect(page.locator('#tokenInput')).toHaveAttribute('type', 'password');
  await page.fill('#tokenInput', E2E_TOKEN);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();

  const authBox = page.locator('#authBox');

  await expect(
    authBox.getByRole('button', { name: 'Sign out', exact: true })
  ).toBeVisible();

  await expect(authBox).toContainText(/Console access|Scoped token session/);
}

test('login links return to the public landing page', async ({ page }) => {
  for (const [selector, destination] of [
    ['.loginBrand', '/landing.html'],
    ['.loginLinks a:has-text("Return to Kestrel overview")', '/landing.html'],
  ]) {
    await page.goto('/#/login');
    await page.locator(selector).click();
    await expect(page).toHaveURL(destination);
  }
  await page.goto('/#/login');
  await expect(page.locator('.loginLinks a[href="/demo.html"]')).toHaveCount(0);
});

test('Launch Console asks a signed-out visitor to sign in, then opens the console', async ({ page }) => {
  await page.goto('/landing.html');
  await page.locator('.headerCta').click();
  await page.fill('#tokenInput', E2E_TOKEN);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Command Center' })).toBeVisible();
});

test('a persistent event gap is reported and polled at the normal pace', async ({ page }) => {
  await signIn(page);
  const reply = (data) => ({ json: { schema_version: '1.0', request_id: 'gap', data } });
  let reads = 0;
  await page.route('**/api/v1/runs/gap-run', (route) => route.fulfill(reply({
    run_id: 'gap-run', target_ref: 'tgt-fixture', revision: 'rev-1', status: 'running', stage: 'EXECUTE',
    started_at: '2026-05-01T12:00:00Z', ended_at: null,
  })));
  await page.route('**/api/v1/runs/gap-run/events?**', (route) => {
    reads += 1;
    return route.fulfill(reply({ next_cursor: null, items: [{ seq: 2, stage: 'DETECT', status: 'completed',
      source: 'fixture', reason_code: 'recorded', summary: 'Recorded event', evidence_refs: [],
      occurred_at: '2026-05-01T12:00:00Z' }] }));
  });
  await page.goto('/#/scan?run=gap-run');
  await expect(page.locator('#content')).toContainText('Event sequence gap detected');
  await page.waitForTimeout(1200);
  // One immediate refetch, then the two second interval. Never a request loop.
  expect(reads).toBeLessThanOrEqual(3);
  await expect(page.locator('#content')).toContainText('Refetching the full ordered stream.');
});

for (const status of [200, 501]) {
  test(`a late Candidate ${status} cannot replace the next page`, async ({ page }) => {
    await signIn(page);

    const path = '**/api/v1/candidate/runs/slow-run';
    let release;

    const gate = new Promise((resolve) => {
      release = resolve;
    });

    await page.route(path, async (route) => {
      await gate;

      const json = {
        schema_version: '1.0',
        request_id: 'slow-response',
      };

      if (status === 501) {
        json.error = { code: 'unsupported_feature' };
      } else {
        json.data = {
          source: 'synthetic_candidate',
          verified_live_finding: false,
          inventory: { status: 'unavailable' },
          receipts: { items: [], next_cursor: null },
        };
      }

      await route.fulfill({ status, json });
    });

    const started = page.waitForRequest(path);

    await page.goto('/#/candidate?run=slow-run');
    await started;

    await page.locator('#nav').getByRole('link', { name: 'Targets & runs' }).click();
    await expect(page.locator('#tTarget')).toBeVisible();

    const received = page.waitForResponse(path);

    release();

    await (await received).finished();

    // Allow the browser to process the body and paint any stale render.
    await page.evaluate(() =>
      new Promise(resolve =>
        requestAnimationFrame(() => requestAnimationFrame(resolve))
      )
    );

    await expect(page.locator('#tTarget')).toBeVisible();
    await expect(page.locator('#content h1')).toHaveText('Onboarding');
  });
}

test('reuse copies an existing target without overwriting a conflicting profile', async ({ page }) => {
  await signIn(page);
  await page.goto('/#/onboarding');

  await page.fill('#tTarget', 'lab-reuse');
  await page.fill('#tRevision', 'r7');
  await page.check('#authz');

  const register = page.getByRole('button', {
    name: 'Register target metadata',
  });

  await register.click();

  await expect(page.getByText('Controller recorded target lab-reuse')).toBeVisible();
  await expect(page.locator('#rTarget')).toHaveValue('lab-reuse');
  await expect(page.locator('#rRevision')).toHaveValue('r7');

  await page.getByRole('button', { name: 'Start run' }).click();
  await expect(page.getByText('Controller accepted run')).toBeVisible();

  await page.reload();

  await page.fill('#tTarget', 'lab-reuse');
  await page.fill('#tRevision', 'r7');
  await page.fill('#tPolicy', 'changed-policy');
  await page.check('#authz');

  await register.click();

  await expect(page.getByText('Target registration: unavailable')).toBeVisible();
  await expect(page.locator('#rTarget')).toHaveValue('lab-1');

  const posts = [];

  page.on('request', req => {
    if (req.method() === 'POST') {
      posts.push(new URL(req.url()).pathname);
    }
  });

  await page.getByRole('button', { name: 'Use existing target' }).click();

  await expect(page.locator('#rTarget')).toHaveValue('lab-reuse');
  await expect(page.locator('#rRevision')).toHaveValue('r7');

  await page.getByRole('button', { name: 'Start run' }).click();
  await expect(page.getByText('Controller accepted run')).toBeVisible();

  expect(posts).toEqual(['/api/v1/runs']);
});

test('fixture banner, sign-in keeps no credential in the browser', async ({ page }) => {
  await page.goto('/#/login');

  await expect(page.locator('#originBanner')).toContainText(
    'STANDALONE FIXTURE — NOT LIVE'
  );

  await signIn(page);

  const storage = await page.evaluate(() => ({
    local: localStorage.length,
    session: sessionStorage.length,
    cookie: document.cookie,
  }));

  expect(storage.local).toBe(0);
  expect(storage.session).toBe(0);
  expect(storage.cookie).not.toContain('kestrel_session'); // HttpOnly
  expect(await page.content()).not.toContain(E2E_TOKEN);
});

test('reading pages never starts work', async ({ page, request }) => {
  await signIn(page);

  const before = await (
    await request.get(`${FIXTURE}/fixture/state`, fixtureAuth)
  ).json();

  for (const p of [
    'overview',
    'scan',
    'graph',
    'inventory',
    'findings',
    'retest',
    'warden',
    'cost',
    'reports',
  ]) {
    await page.goto(`/#/${p}?run=fx-run-9999`);
    await page.waitForTimeout(150);
  }

  const after = await (
    await request.get(`${FIXTURE}/fixture/state`, fixtureAuth)
  ).json();

  expect(after.mutations).toBe(before.mutations);
  expect(after.runs).toBe(before.runs);
});

test('onboarding → approval → findings → reports → synthetic retest, untrusted text inert', async ({ page, request }) => {
  await signIn(page);
  await page.goto('/#/onboarding');

  await page.check('#authz');

  await page.getByRole('button', {
    name: 'Register target metadata',
  }).click();

  await expect(
    page.getByText('Controller recorded target lab-1')
  ).toBeVisible();

  await page.getByRole('button', { name: 'Start run' }).click();

  const accepted = page.getByText(/Controller accepted run (fx-run-\d{4})/);

  await expect(accepted).toBeVisible();

  const runId = (await accepted.textContent()).match(/fx-run-\d{4}/)[0];

  await page.getByRole('link', { name: 'Open live scan' }).click();

  await expect(page.locator('#content')).toContainText(
    'awaiting_approval',
    { timeout: 15_000 }
  );

  await page.goto(`/#/warden?run=${runId}`);

  const approve = page.getByRole('button', {
    name: 'Approve this digest',
  });

  await expect(page.locator('#content')).toContainText('Integrity: unknown');

  await page.getByRole('button', {
    name: 'Refresh approvals and audit',
  }).click();

  await expect(
    page.getByText('Run status: awaiting_approval')
  ).toBeVisible();

  await expect(approve).toBeEnabled();
  await approve.click();

  await expect(
    page.getByText('Warden recorded "approve"')
  ).toBeVisible();

  await expect(
    page.getByText('Run status: completed')
  ).toBeVisible({ timeout: 15_000 });

  await expect(approve).toBeDisabled();

  await expect(page.locator('#content')).toContainText('Integrity: valid');
  await expect(page.locator('#content')).toContainText('Completeness: unknown');

  await expect(
    page.getByRole('table', { name: 'Audit records' }).locator('tbody tr')
  ).toHaveCount(4);

  await page.goto(`/#/scan?run=${runId}`);

  await expect(page.locator('#content')).toContainText(
    'Run is completed',
    { timeout: 20_000 }
  );

  await page.goto(`/#/deployments?run=${runId}`);

  await expect(page.locator('#content h1')).toContainText(
    'Deployment intelligence'
  );

  await expect(page.locator('#content')).toContainText(
    'Historical snapshot unavailable'
  );

  const recordedEvents = page.getByRole('table', {
    name: 'Deployment and run event history',
  });

  await expect(recordedEvents).toBeVisible();

  const inspectEvent = page.getByRole('button', {
    name: /Inspect event/,
  }).first();

  if (await inspectEvent.count()) {
    await inspectEvent.click();

    await expect(page.locator('.deployInspector')).toContainText(
      'Recorded event'
    );
  }

  await page.screenshot({
    path: 'test-results/evidence/screenshots/refinement/deployment-intelligence-fixture.png',
    fullPage: true,
  });

  await page.goto(`/#/replay?run=${runId}`);

  await expect(page.locator('#content')).toContainText(
    'RECORDED SYNTHETIC REPLAY'
  );

  await expect(
    page.getByRole('slider', { name: 'Select recorded event' })
  ).toBeEnabled();

  const eventCounter = page.locator('.replayCounter');

  await expect(eventCounter).toContainText('recorded events');

  if (await page.getByRole('button', { name: 'Next event' }).isEnabled()) {
    const beforeReplay = await eventCounter.textContent();

    await page.getByRole('button', { name: 'Next event' }).click();

    await expect(eventCounter).not.toHaveText(beforeReplay);
  }

  await page.getByLabel('Replay speed').selectOption('2');

  await page.getByRole('button', { name: 'Play replay' }).click();

  await expect(
    page.getByRole('button', { name: 'Pause replay' })
  ).toHaveAttribute('aria-pressed', 'true');

  await page.waitForTimeout(650);

  await page.getByRole('button', { name: 'Pause replay' }).click();

  await expect(
    page.getByRole('button', { name: 'Play replay' })
  ).toHaveAttribute('aria-pressed', 'false');

  await page.screenshot({
    path: 'test-results/evidence/screenshots/refinement/mission-replay-fixture.png',
    fullPage: true,
  });

  await page.goto(`/#/findings?run=${runId}`);

  await expect(page.locator('#content')).toContainText(
    "Quote total mismatch <img src=x onerror=alert('fixture-xss')>"
  );

  await page.getByRole('searchbox', {
    name: 'Search findings',
  }).fill('no matching finding');

  await expect(page.locator('#content')).toContainText(
    'No findings in this group.'
  );

  await page.getByRole('searchbox', {
    name: 'Search findings',
  }).fill('');

  expect(await page.locator('#content img').count()).toBe(0);
  expect(await page.locator('#content script').count()).toBe(0);

  await expect(page.locator('#content')).not.toContainText(
    'fixture-should-be-redacted'
  );

  await page.screenshot({
    path: 'test-results/evidence/screenshots/fixture-findings.png',
    fullPage: true,
  });

  await page.goto(`/#/inventory?run=${runId}`);

  await page.getByRole('searchbox', {
    name: 'Search endpoint paths',
  }).fill('no-matching-route');

  await expect(page.locator('#content')).toContainText(
    'No records returned.'
  );

  await page.getByRole('searchbox', {
    name: 'Search endpoint paths',
  }).fill('');

  await page.goto(`/#/graph?run=${runId}`);

  await page.getByRole('searchbox', {
    name: 'Search graph nodes',
  }).fill('no-matching-node');

  await expect(page.locator('.graphView')).toContainText(
    'No matching nodes.'
  );

  await page.getByRole('searchbox', {
    name: 'Search graph nodes',
  }).fill('');

  await page.locator('.graphView g[role="button"]').first().click();

  await expect(page.locator('.graphNodeInspector')).toContainText(
    'Node ID'
  );

  await page.goto(`/#/warden?run=${runId}`);

  await expect(page.locator('#content')).toContainText('Integrity: valid');
  await expect(page.locator('#content')).toContainText('Completeness: unknown');

  await page.screenshot({
    path: 'test-results/evidence/screenshots/fixture-warden.png',
    fullPage: true,
  });

  await page.goto(`/#/cost?run=${runId}`);

  await expect(page.locator('#content')).toContainText(
    'Measurement source: fixture'
  );

  await page.goto(`/#/overview?run=${runId}`);

  await expect(page.locator('#content')).toContainText('completed');

  await page.screenshot({
    path: 'test-results/evidence/screenshots/fixture-overview.png',
    fullPage: true,
  });

  await page.goto(`/#/reports?run=${runId}`);

  const json = page.locator(
    `a[href="/api/v1/runs/${runId}/report.json"]`
  );

  await expect(json).toBeVisible();

  const [download] = await Promise.all([
    page.waitForEvent('download'),
    json.click(),
  ]);

  expect(download.suggestedFilename()).toBe(
    `kestrel-report-${runId}.json`
  );

  // An independent fixture deployer advances the revision outside Product.
  const deployed = await request.post(`${FIXTURE}/v1/events/deploy`, {
    headers: {
      Authorization: `Bearer ${E2E_DEPLOYER}`,
      'Idempotency-Key': 'e2e-deploy-r2',
    },
    data: {
      schema_version: '1.0',
      data: {
        source: 'deploy',
        event_id: 'e2e-r2',
        target_ref: 'lab-1',
        previous_revision: 'r1',
        revision: 'r2',
      },
    },
  });

  expect(deployed.status()).toBe(200);

  const finding = `fx-finding-${runId}-1`;

  await page.goto(`/#/finding?run=${runId}&id=${finding}`);

  await page.getByRole('link', { name: 'Request retest' }).click();

  await expect(page.locator('#rtFinding')).toHaveValue(finding);

  await page.fill('#rtRevision', 'r2');

  await page.getByRole('button', { name: 'Request retest' }).click();
  await page.getByRole('link', { name: 'Watch retest run' }).click();

  const outcome = page.getByRole('heading', {
    name: 'Synthetic retest outcome',
  });

  await expect(outcome).toBeVisible({ timeout: 15_000 });

  await expect(page.locator('#content')).toContainText(
    `${finding}: fixed (r1 → r2)`
  );

  const retestId = new URLSearchParams(
    new URL(page.url()).hash.split('?')[1]
  ).get('run');

  await page.goto(`/#/overview?run=${retestId}`);

  await expect(page.locator('#content h1')).toHaveText('Overview');
  await expect(outcome).toBeVisible();

  await page.getByRole('link', { name: 'Open retest report' }).click();

  await page.getByRole('button', {
    name: 'Preview Markdown report',
  }).click();

  const preview = page.getByLabel('Report preview');

  await expect(preview).toContainText(`Original finding: ${finding}`);
  await expect(preview).toContainText('Outcome: **fixed**');

  expect(dialogs).toEqual([]);
});

test('controller outage shows unavailable and substitutes nothing', async ({ page, request }) => {
  await signIn(page);

  await request.post(
    `${FIXTURE}/fixture/scenario/unavailable`,
    fixtureAuth
  );

  try {
    // Product health cache is 5 seconds.
    await page.waitForTimeout(5500);

    await page.goto('/#/findings?run=fx-run-0001');

    await expect(page.locator('#originBanner')).toContainText(
      'CONTROLLER UNAVAILABLE',
      { timeout: 20_000 }
    );

    await expect(page.locator('#content')).toContainText('unavailable');

    await expect(page.locator('#content')).not.toContainText(
      'Quote total mismatch'
    );
  } finally {
    await request.post(
      `${FIXTURE}/fixture/scenario/valid`,
      fixtureAuth
    );
  }
});
