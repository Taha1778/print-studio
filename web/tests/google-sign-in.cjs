// Regression: a settings outage must not disable the independent OAuth entry point.
const { chromium, expect } = require('@playwright/test');
const assert = require('node:assert/strict');
(async () => {
  const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.route('**/api/shop/**', route => route.fulfill({
      status: 503, contentType: 'application/json',
      body: JSON.stringify({error: {message: 'Temporarily unavailable'}})
    }));
    for (const width of [1440, 390]) {
      await page.setViewportSize({width, height: 900});
      await page.goto('http://127.0.0.1:3100/login');
      const google = page.getByRole('link', {name: 'Continue with Google'});
      await expect(google).toBeVisible();
      await expect(google).toHaveAttribute('href', '/api/google/start');
      assert(!(await google.getAttribute('class')).includes('disabled'));
      await expect(page.getByText('Google sign-in will be available soon.')).toHaveCount(0);
      await page.screenshot({path: `/home/ubuntu/print-studio-migration-private/google-sign-in-${width}.png`});
    }
    const start = await page.request.get('http://127.0.0.1:3100/api/google/start', {maxRedirects: 0});
    assert.equal(start.status(), 307);
    const url = new URL(start.headers().location);
    assert.equal(url.hostname, 'accounts.google.com');
    assert.equal(url.searchParams.get('redirect_uri'), (process.env.SHOP_TEST_ORIGIN || 'https://your-host.example.ts.net:8443') + '/api/google/callback');
    assert.equal(url.searchParams.get('code_challenge_method'), 'S256');
    assert(url.searchParams.get('state'));
    assert(url.searchParams.get('nonce'));
    assert(start.headers()['set-cookie'].includes('HttpOnly'));
    console.log('PASS: Google entry works despite settings outage; desktop/mobile; OAuth redirect, PKCE, state and nonce.');
  } finally { await browser.close(); }
})().catch(e => { console.error(e.message); process.exit(1); });
