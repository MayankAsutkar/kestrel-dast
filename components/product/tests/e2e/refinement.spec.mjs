import { test, expect } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import path from 'node:path';

const shots = path.resolve('evidence/screenshots/refinement');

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

test('presentation supports buttons, keyboard navigation and mobile layout', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/presentation.html');
  await expect(page.locator('.presSynthetic')).toContainText('NO LIVE SECURITY OPERATIONS');
  await expect(page.locator('#slideTitle')).toContainText('Security that never stands still');
  await page.getByRole('button', { name: 'Next' }).click();
  await expect(page.locator('#slideCount')).toHaveText('02 / 08');
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('#slideCount')).toHaveText('03 / 08');
  await page.getByRole('button', { name: 'Previous' }).click();
  await expect(page.locator('#slideCount')).toHaveText('02 / 08');
  await mkdir(shots, { recursive: true });
  await page.screenshot({ path: path.join(shots, 'judge-presentation-desktop.png'), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator('body')).toHaveJSProperty('scrollWidth', 390);
  await page.screenshot({ path: path.join(shots, 'judge-presentation-mobile.png'), fullPage: true });
});

test('login clearly distinguishes unavailable Google sign-in from working scoped-token path', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');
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
