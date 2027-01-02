import { test, expect } from '@playwright/test';
import { mkdir, writeFile, stat } from 'node:fs/promises';
import { join } from 'node:path';
import { E2E_TOKEN } from '../../playwright.config.mjs';

const shots = 'test-results/evidence/screenshots/final';

const sizes = [
  ['1920x1080', 1920, 1080],
  ['1440x900', 1440, 900],
  ['1024x768', 1024, 768],
  ['768x1024', 768, 1024],
  ['390x844', 390, 844],
];

test.describe.configure({ mode: 'serial' });

async function signIn(page) {
  await page.goto('/#/login');
  await page.locator('#tokenInput').fill(E2E_TOKEN);
  await page.getByRole('button', {
    name: 'Sign in',
    exact: true,
  }).click();

  const authBox = page.locator('#authBox');

  await expect(
    authBox.getByRole('button', {
      name: 'Sign out',
      exact: true,
    })
  ).toBeVisible();

  await expect(authBox).toContainText(
    /Console access|Scoped token session/
  );
}

test('new synthetic visualizations work and all landing layouts fit', async ({ browser }) => {
  await mkdir(shots, { recursive: true });

  for (const [name, width, height] of sizes) {
    const page = await browser.newPage({
      viewport: { width, height },
      deviceScaleFactor: 1,
    });

    const errors = [];

    page.on('pageerror', error => errors.push(error.message));

    page.on('console', message => {
      if (message.type() === 'error') {
        errors.push(message.text());
      }
    });

    await page.goto('/landing.html');

    await expect(page.locator('#cityStage')).toBeVisible();

    await page.locator('#cityFilter').selectOption('shadow');

    await expect(
      page.locator('.cityBuilding:visible')
    ).toHaveCount(1);

    await expect(
      page.locator('#apiRows tr:visible')
    ).toHaveCount(1);

    await page.locator('[data-city="2"]').click();

    await expect(page.locator('#cityPath')).toContainText(
      '/internal/fares'
    );

    await page.locator('[data-rule="2"]').click();

    await expect(page.locator('#ruleInvariant')).toContainText(
      'REFUNDS'
    );

    await page.locator('[data-proof="3"]').click();

    await expect(page.locator('#proofHeading')).toContainText(
      'supported state'
    );

    await page.locator('#budgetToggle').click();

    await expect(page.locator('#budgetStateHeading')).toContainText(
      'pauses'
    );

    await page.locator('[data-arch="3"]').click();

    await expect(
      page.locator('.archModule.active')
    ).toHaveAttribute('data-module', '3');

    await page.locator('#cityFilter').selectOption('all');
    await page.locator('[data-city="0"]').click();
    await page.locator('[data-rule="0"]').click();
    await page.locator('[data-proof="0"]').click();
    await page.locator('#budgetToggle').click();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - innerWidth
    );

    expect(
      overflow,
      `horizontal overflow at ${name}`
    ).toBeLessThanOrEqual(1);

    expect(errors).toEqual([]);

    await page.screenshot({
      path: `${shots}/landing-${name}.png`,
      fullPage: true,
      animations: 'disabled',
    });

    if (name === '1440x900' || name === '390x844') {
      for (const id of [
        'platform',
        'architecture',
        'capabilities',
        'change-story',
        'how-it-works',
        'console',
        'business',
        'safety',
        'knowledge',
        'inventory',
        'api-city',
        'rule-lab',
        'proof-lab',
        'budget-lab',
        'faq',
      ]) {
        await page.locator(`#${id}`).screenshot({
          path: `${shots}/section-${id}-${name}.png`,
          animations: 'disabled',
        });
      }

      await page.locator('.siteFooter').screenshot({
        path: `${shots}/section-footer-${name}.png`,
        animations: 'disabled',
      });
    }

    await page.close();
  }
});

test('signed-in command center has an honest no-run state at desktop and mobile sizes', async ({ browser }, testInfo) => {
  for (const [label, width, height] of [
    ['desktop', 1440, 900],
    ['mobile', 390, 844],
  ]) {
    const page = await browser.newPage({
      viewport: { width, height },
      deviceScaleFactor: 1,
    });

    await signIn(page);

    await expect(
      page.getByRole('heading', { name: 'Command Center' })
    ).toBeVisible();

    await expect(
      page.getByRole('heading', {
        name: 'Start with an authorized run.',
      })
    ).toBeVisible();

    await expect(
      page.getByText('No run selected')
    ).toBeVisible();

    await expect(
      page.locator('#content')
    ).not.toContainText('Operator view');

    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth - innerWidth
      )
    ).toBeLessThanOrEqual(1);

    await page.screenshot({
      path: testInfo.outputPath(`overview-no-run-${label}.png`),
      fullPage: true,
      animations: 'disabled',
    });

    await page.close();
  }
});

test('authenticated console pages remain readable at desktop, tablet and mobile', async ({ browser }) => {
  test.setTimeout(120_000);

  const routes = [
    'overview',
    'onboarding',
    'scan',
    'graph',
    'inventory',
    'findings',
    'retest',
    'warden',
    'cost',
    'reports',
    'candidate',
  ];

  let runId = null;

  for (const [name, width, height] of [
    sizes[1],
    sizes[3],
    sizes[4],
  ]) {
    const page = await browser.newPage({
      viewport: { width, height },
      deviceScaleFactor: 1,
    });

    const errors = [];

    page.on('pageerror', error => errors.push(error.message));

    await signIn(page);

    if (!runId) {
      await page.goto('/#/onboarding');

      await page.locator('#tTarget').fill('lab-ui-capture');
      await page.locator('#rTarget').fill('lab-ui-capture');

      await page.check('#authz');

      await page.getByRole('button', {
        name: 'Register target metadata',
      }).click();

      await expect(
        page.getByText('Controller recorded target lab-ui-capture')
      ).toBeVisible();

      await page.getByRole('button', {
        name: 'Start run',
      }).click();

      const accepted = page.getByText(
        /Controller accepted run (fx-run-\d{4})/
      );

      await expect(accepted).toBeVisible();

      runId = (await accepted.textContent()).match(/fx-run-\d{4}/)[0];

      await page.goto(`/#/scan?run=${runId}`);

      await expect(page.locator('#content')).toContainText(
        'awaiting_approval',
        { timeout: 15_000 }
      );

      await page.goto(`/#/warden?run=${runId}`);

      await page.getByRole('button', {
        name: 'Approve this digest',
      }).click();

      await expect(
        page.getByText('Warden recorded "approve"')
      ).toBeVisible();

      await page.goto(`/#/scan?run=${runId}`);

      await expect(page.locator('#content')).toContainText(
        'Run is completed',
        { timeout: 20_000 }
      );
    }

    for (const route of routes) {
      await page.goto(`/#/${route}?run=${runId}`);

      await expect(page.locator('#content')).toBeVisible();

      await page.waitForFunction(
        () =>
          document.querySelector('#content h1') ||
          document.querySelector('#content [role="alert"]')
      );

      if (
        !(await page.locator('#content h1').count()) &&
        route !== 'candidate'
      ) {
        await page.reload();

        await page.waitForFunction(
          () =>
            document.querySelector('#content h1') ||
            document.querySelector('#content [role="alert"]')
        );
      }

      if (route !== 'candidate') {
        await expect(
          page.locator('#content h1')
        ).toBeVisible();
      }

      await expect(
        page.locator('#content .spinner')
      ).toHaveCount(0);

      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - innerWidth
      );

      expect(
        overflow,
        `console ${route} overflow at ${name}`
      ).toBeLessThanOrEqual(1);

      await page.screenshot({
        path: `${shots}/console-${route}-${name}.png`,
        fullPage: true,
        animations: 'disabled',
      });
    }

    expect(errors).toEqual([]);

    await page.close();
  }
});

test('Edge lab performance and resource measurements', async ({ browser }) => {
  const page = await browser.newPage({
    viewport: {
      width: 1440,
      height: 900,
    },
    deviceScaleFactor: 1,
  });

  const browserErrors = [];
  const failedRequests = [];

  page.on('pageerror', error => browserErrors.push(error.message));

  page.on('console', message => {
    if (message.type() === 'error') {
      browserErrors.push(message.text());
    }
  });

  page.on('requestfailed', request => {
    failedRequests.push(
      `${request.method()} ${request.url()} ${request.failure()?.errorText}`
    );
  });

  await page.addInitScript(() => {
    window.__kestrelPerf = {
      lcp: null,
      cls: 0,
      shifts: 0,
      eventDurations: [],
    };

    new PerformanceObserver(list => {
      for (const entry of list.getEntries()) {
        window.__kestrelPerf.lcp = entry.startTime;
      }
    }).observe({
      type: 'largest-contentful-paint',
      buffered: true,
    });

    new PerformanceObserver(list => {
      for (const entry of list.getEntries()) {
        if (!entry.hadRecentInput) {
          window.__kestrelPerf.cls += entry.value;
          window.__kestrelPerf.shifts++;
        }
      }
    }).observe({
      type: 'layout-shift',
      buffered: true,
    });

    if (PerformanceObserver.supportedEntryTypes.includes('event')) {
      new PerformanceObserver(list => {
        for (const entry of list.getEntries()) {
          if (entry.interactionId) {
            window.__kestrelPerf.eventDurations.push(entry.duration);
          }
        }
      }).observe({
        type: 'event',
        buffered: true,
        durationThreshold: 16,
      });
    }
  });

  const cdp = await page.context().newCDPSession(page);

  await cdp.send('Performance.enable');

  await page.goto('/landing.html', {
    waitUntil: 'networkidle',
  });

  await page.waitForTimeout(1000);

  const before = await cdp.send('Performance.getMetrics');

  // RAF callback rate measures render-loop activity.
  // It does not measure display FPS.
  const rafCallbacksPerSecond = await page.evaluate(
    () =>
      new Promise(resolve => {
        let frames = 0;
        const start = performance.now();

        const frame = now => {
          frames++;

          if (now - start < 2000) {
            requestAnimationFrame(frame);
          } else {
            resolve(
              Math.round((frames * 1000) / (now - start))
            );
          }
        };

        requestAnimationFrame(frame);
      })
  );

  const interactionStart = Date.now();

  await page.locator('[data-arch="3"]').click();

  await expect(page.locator('#archDetail')).toContainText(
    'safety enforcement'
  );

  const interactionMs = Date.now() - interactionStart;

  const after = await cdp.send('Performance.getMetrics');

  const metrics = Object.fromEntries(
    after.metrics.map(metric => [metric.name, metric.value])
  );

  const beforeMetrics = Object.fromEntries(
    before.metrics.map(metric => [metric.name, metric.value])
  );

  const web = await page.evaluate(() => ({
    lcpMs: window.__kestrelPerf.lcp,

    cls: window.__kestrelPerf.cls,

    layoutShifts: window.__kestrelPerf.shifts,

    maxObservedEventDurationMs:
      window.__kestrelPerf.eventDurations.length
        ? Math.max(...window.__kestrelPerf.eventDurations)
        : null,

    navigation:
      performance.getEntriesByType('navigation')[0]?.toJSON(),

    resourceCount:
      performance.getEntriesByType('resource').length,

    jsTransferBytes: performance
      .getEntriesByType('resource')
      .filter(
        r =>
          r.initiatorType === 'script' ||
          r.name.endsWith('.js')
      )
      .reduce((sum, r) => sum + r.transferSize, 0),

    heapBytes:
      performance.memory?.usedJSHeapSize ?? null,
  }));

  const assetSizes = {};

  for (const file of [
    'ui/js/three-bird.bundle.js',
    'ui/js/landing.js',
    'ui/js/landing-extras.js',
    'ui/css/landing.css',
    'ui/css/landing-extras.css',
  ]) {
    assetSizes[file] = (await stat(file)).size;
  }

  const result = {
    label: browser.version() + ' headless local lab, 1440x900, standalone synthetic fixture. Synthetic timings only.',

    measuredAt: new Date().toISOString(),

    ...web,

    rafCallbacksPerSecond,

    clickToAssertMs: interactionMs,

    cpuTaskSecondsOverSample:
      (metrics.TaskDuration ?? 0) -
      (beforeMetrics.TaskDuration ?? 0),

    jsHeapCdpBytes: metrics.JSHeapUsedSize ?? null,

    domNodes: metrics.Nodes ?? null,

    assetSizes,

    browserErrors,

    failedRequests,
  };

  await mkdir('test-results/evidence/performance', {
    recursive: true,
  });

  await writeFile(
    join('test-results/evidence/performance', 'lab-metrics.json'),
    JSON.stringify(result, null, 2)
  );

  expect(browserErrors).toEqual([]);
  expect(failedRequests).toEqual([]);

  await page.close();
});