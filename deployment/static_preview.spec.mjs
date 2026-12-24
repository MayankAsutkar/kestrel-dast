import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(new URL('../components/product/package.json', import.meta.url));
const { test, expect } = require('@playwright/test');
const reviewDirectory = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../.integration-local/static-preview-review');

for (const [name, width, height] of [['desktop', 1440, 900], ['mobile', 390, 844]]) {
  test(`static synthetic preview works at ${name} size`, async ({ browser }) => {
    const page = await browser.newPage({ viewport: { width, height } });
    const errors = [];
    const apiRequests = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('requestfailed', request => errors.push(`${request.method()} ${request.url()}: ${request.failure()?.errorText}`));
    page.on('response', response => { if (response.status() >= 400) errors.push(`${response.status()} ${response.url()}`); });
    page.on('request', request => { if (/\/api\//.test(request.url())) apiRequests.push(request.url()); });
    await page.goto('/index.html');
    await expect(page.locator('#siteStatus')).toContainText('STATIC SYNTHETIC DEMO');
    await expect(page.locator('.headerCta')).toHaveAttribute('href', './demo.html');
    if (width < 600) {
      await page.locator('.menuToggle').click();
      await expect(page.locator('#siteNav')).toHaveClass(/open/);
      await page.locator('#siteNav a[href="#capabilities"]').click();
      await expect(page.locator('#siteNav')).not.toHaveClass(/open/);
    }
    await mkdir(reviewDirectory, { recursive: true });
    await page.screenshot({ path: path.join(reviewDirectory, `landing-${name}.png`), fullPage: true });
    await (width < 600 ? page.locator('.heroCopy a[href="./demo.html"]') : page.locator('.headerCta')).click();
    await expect(page).toHaveURL(/\/demo\.html$/);
    await expect(page.getByRole('status')).toContainText('NOT LIVE SECURITY OPERATIONS');
    await page.getByRole('tab', { name: 'Knowledge graph' }).click();
    await expect(page.locator('.demoGraph')).toBeVisible();
    await page.getByRole('tab', { name: 'API inventory' }).click();
    await expect(page.getByRole('table', { name: 'Synthetic endpoint inventory' })).toContainText('/v1/bookings');
    expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)).toBe(false);
    await page.screenshot({ path: path.join(reviewDirectory, `demo-${name}.png`), fullPage: true });
    await page.locator('.siteBrand').click();
    await expect(page).toHaveURL(/\/index\.html$/);
    expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)).toBe(false);
    expect(apiRequests).toEqual([]);
    expect(errors).toEqual([]);
    await page.close();
  });
}
