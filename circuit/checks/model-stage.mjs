/** Browser check of the <ModelStage> view on the About page. Needs the built site running. */
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';

const require = createRequire(new URL('../../artwork-resources/pcb-art/preview-source/package.json', import.meta.url));
const { chromium: playwright } = require('playwright');
const chromiumModule = require('@sparticuz/chromium');
const chromium = chromiumModule.default || chromiumModule;

const base = process.env.BROWSER_BASE || 'http://127.0.0.1:8787';
const out = process.env.BROWSER_OUTPUT || '/tmp/blanks-browser';
const route = '/docs/overview/';
const model = '/assets/models/plain-3u-8hp.stl';
await mkdir(out, { recursive: true });

// CI extracts a Linux headless shell; BROWSER_EXECUTABLE selects a native browser instead.
const executablePath = process.env.BROWSER_EXECUTABLE || await chromium.executablePath();
const args = process.env.BROWSER_EXECUTABLE ? ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] : chromium.args;

async function verify(size, viewport, colorScheme) {
  const mobile = size === 'phone';
  // The CI browser runs as a single process and exits with its context, so launch one per case.
  const browser = await playwright.launch({ executablePath, headless: true, args });
  const context = await browser.newContext({ viewport, colorScheme, isMobile: mobile, hasTouch: mobile });
  try {
    const page = await context.newPage();
    const problems = [];
    const modelRequests = [];
    page.on('pageerror', error => problems.push(`page error: ${error.message}`));
    page.on('console', message => { if (message.type() === 'error') problems.push(`console: ${message.text()}`); });
    page.on('response', response => { if (response.status() >= 400) problems.push(`${response.status()} ${response.url()}`); });
    page.on('request', request => { if (new URL(request.url()).pathname === model) modelRequests.push(request.url()); });

    const response = await page.goto(base + route, { waitUntil: 'networkidle' });
    assert.equal(response.status(), 200);
    const stage = page.locator('.zcd-stage');
    assert.equal(await stage.count(), 1);
    await stage.scrollIntoViewIfNeeded();
    const start = stage.getByRole('button', { name: 'Load 3D view' });
    await start.waitFor();
    assert.equal(modelRequests.length, 0, 'the model must not download before the reader asks');

    await start.click();
    await stage.locator('canvas').first().waitFor();
    await stage.locator('.zcd-stage__cover').waitFor({ state: 'detached' });
    assert(modelRequests.length > 0, 'the model file was not requested');

    const view = stage.locator('.zcd-stage__viewport');
    await page.waitForTimeout(500);
    const first = await view.screenshot();
    await view.focus();
    for (let step = 0; step < 6; step++) await page.keyboard.press('ArrowRight');
    await page.waitForTimeout(500);
    assert(!first.equals(await view.screenshot()), 'the view did not turn');

    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'horizontal overflow');
    await page.screenshot({ path: `${out}/model-stage-${size}-${colorScheme}.png` });
    assert.deepEqual(problems, []);
  } finally {
    await browser.close();
  }
}

for (const [size, viewport] of [['desktop', { width: 1440, height: 1000 }], ['phone', { width: 390, height: 844 }]]) {
  for (const colorScheme of ['light', 'dark']) {
    await verify(size, viewport, colorScheme);
    console.log(`PASS ${size} ${colorScheme}: 3D view loads on request, draws and turns`);
  }
}
