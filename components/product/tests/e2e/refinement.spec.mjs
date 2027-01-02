import { test, expect } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import path from 'node:path';
import { E2E_TOKEN } from '../../playwright.config.mjs';

const shots = path.resolve('test-results/evidence/screenshots/refinement');

test('isolated synthetic demo is interactive and makes no operational API calls', async ({ page }) => {
  const apiRequests = [];
  page.on('request', request => { if (/\/api\//.test(request.url())) apiRequests.push(request.url()); });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/demo.html');
  await expect(page.getByRole('status')).toContainText('NOT LIVE SECURITY OPERATIONS');
  await page.getByRole('tab', { name: 'Knowledge graph' }).click();
  await page.getByRole('button', { name: /Inspect synthetic resource/ }).click();
  await expect(page.locator('.demoNodeInfo')).toContainText('synthetic resource node');
  await page.getByRole('tab', { name: 'API inventory' }).click();
  await page.getByLabel('Filter synthetic API classification').selectOption('unknown');
  await expect(page.getByRole('table', { name: 'Synthetic endpoint inventory' })).toContainText('/v1/refunds/preview');
  await expect(page.getByRole('table', { name: 'Synthetic endpoint inventory' })).not.toContainText('/v1/bookings');
  await page.getByRole('tab', { name: 'Warden decision' }).click();
  await expect(page.getByText('No endpoint is contacted')).toBeVisible();
  await page.getByRole('tab', { name: 'Overview' }).click();
  await mkdir(shots, { recursive: true });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.join(shots, 'public-demo-desktop.png'), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator('body')).toHaveJSProperty('scrollWidth', 390);
  await page.screenshot({ path: path.join(shots, 'public-demo-mobile.png'), fullPage: true });
  expect(apiRequests).toEqual([]);
});

test('normal Product does not expose Judge Presentation', async ({ page }) => {
  await page.goto('/#/login');
  await expect(page.locator('a[href="/presentation.html"]')).toHaveCount(0);
  await page.getByLabel('Controller bearer token').fill(E2E_TOKEN);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Command Center' })).toBeVisible();
  await expect(page.locator('#nav')).not.toContainText('Judge Presentation');
  await expect(page.locator('#legalFooter')).not.toContainText('Judge Presentation');
  await page.getByRole('button', { name: 'Open command palette' }).click();
  await expect(page.locator('#commandPalette')).not.toContainText('Judge Presentation');
  const response = await page.request.get('/presentation.html');
  expect(response.status()).toBe(404);
});

test('login clearly distinguishes unavailable Google sign-in from working scoped-token path', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/#/login');
  const google = page.getByRole('button', { name: 'Continue with Google' });
  await expect(google).toBeDisabled();
  await expect(page.locator('#googleAuthState')).toContainText('Configuration required');
  await expect(page.getByLabel('Controller bearer token')).toBeVisible();
  await mkdir(shots, { recursive: true });
  await page.screenshot({ path: path.join(shots, 'scoped-token-login-desktop.png'), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator('body')).toHaveJSProperty('scrollWidth', 390);
  await page.screenshot({ path: path.join(shots, 'scoped-token-login-mobile.png'), fullPage: true });
});
