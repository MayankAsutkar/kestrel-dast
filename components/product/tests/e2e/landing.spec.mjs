import { expect, test } from '@playwright/test';

test('public experience is interactive and usable at desktop and mobile widths', async ({ browser }) => {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/landing.html');
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Security that');
  await expect(page.locator('a[href="/demo.html"]')).toHaveCount(0);
  await expect(page.locator('.siteFooter a[href="/index.html#/overview"]')).toHaveCount(2);
  await expect(page.locator('#siteStatus')).toContainText('DEMO ENVIRONMENT');
  await expect(page.locator('#birdStage.webglReady canvas')).toBeVisible();
  await page.locator('.heroVisual').screenshot({ path: 'test-results/evidence/screenshots/landing-hero-3d.png' });
  await page.locator('[data-arch="3"]').click();
  await expect(page.locator('#archDetail')).toContainText('safety enforcement');
  await page.locator('[data-stage="4"]').click();
  await expect(page.locator('#stageDetail')).toContainText(/deterministic verification/i);
  await expect(page.locator('.orbital .orbitCanvas')).toBeVisible();
  await page.locator('.orbital').screenshot({ path: 'test-results/evidence/screenshots/landing-lifecycle-3d.png' });
  await page.locator('[data-preview="4"]').click();
  await expect(page.locator('#previewContent')).toContainText('Warden');
  await page.locator('[data-policy="5"]').click();
  await expect(page.locator('#policyDetail')).toContainText('emergency halt');
  await expect(page.locator('.wardenCore.webglReady canvas')).toBeVisible();
  await page.locator('.wardenDemoStates [data-state="blocked"]').click();
  await expect(page.locator('#policyDetail')).toContainText('BLOCKED');
  await page.locator('.safetyRoute').screenshot({ path: 'test-results/evidence/screenshots/landing-warden-3d.png' });
  await page.locator('#apiFilter').selectOption('shadow');
  await expect(page.locator('#apiRows tr:visible')).toHaveCount(1);
  await page.locator('#graphZoomIn').click();
  await page.locator('.graphNode[data-node="Booking endpoint"]').click();
  await expect(page.locator('#graphInspector')).toContainText('BOOKING ENDPOINT');
  for (const name of ['Application', 'Workflow']) {
    await page.getByLabel('Search synthetic graph nodes').fill(name);
    await expect(page.locator('.graphNode.selected')).toHaveAttribute('data-node', name);
  }
  await page.getByRole('button', { name: '3D view' }).click();
  await expect(page.locator('.graph3DViewport canvas')).toBeVisible();
  await page.locator('.graph3DViewport').screenshot({ path: 'test-results/evidence/screenshots/landing-graph-3d.png' });
  await page.getByRole('button', { name: '2D view' }).click();
  await expect(page.locator('#demoGraph')).toBeVisible();
  await page.screenshot({ path: 'test-results/evidence/screenshots/landing-desktop.png', fullPage: true });
  expect(errors).toEqual([]);

  const mobile = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 });
  mobile.on('pageerror', error => errors.push(error.message));
  await mobile.goto('/landing.html');
  await mobile.locator('.menuToggle').click();
  await expect(mobile.locator('#siteNav')).toHaveClass(/open/);
  await mobile.locator('#siteNav a[href="#capabilities"]').click();
  await expect(mobile.locator('#siteNav')).not.toHaveClass(/open/);
  const overflow = await mobile.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  expect(overflow).toBe(false);
  await mobile.screenshot({ path: 'test-results/evidence/screenshots/landing-mobile.png', fullPage: true });
  expect(errors).toEqual([]);
  await page.close();
  await mobile.close();
});

test('console command palette lists supported pages and closes by keyboard', async ({ page }) => {
  await page.goto('/#/login');
  await page.keyboard.press('Control+k');
  await expect(page.getByRole('dialog', { name: 'Command palette' })).toBeVisible();
  await page.getByRole('searchbox', { name: 'Search commands' }).fill('warden');
  await expect(page.getByRole('dialog')).toContainText('Warden Safety Center');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
});
