/** Browser check of the panel catalog and its 3D views. Needs the built site running. */
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, readFile } from 'node:fs/promises';

const require = createRequire(new URL('../../artwork-resources/pcb-art/preview-source/package.json', import.meta.url));
const { chromium: playwright } = require('playwright');
const chromiumModule = require('@sparticuz/chromium');
const chromium = chromiumModule.default || chromiumModule;

const base = process.env.BROWSER_BASE || 'http://127.0.0.1:8787';
const out = process.env.BROWSER_OUTPUT || '/tmp/blanks-browser';
const models = new URL('../public/assets/models/panels/', import.meta.url);
const { items } = JSON.parse(await readFile(new URL('manifest.json', models), 'utf8'));
await mkdir(out, { recursive: true });

// CI extracts a Linux headless shell; BROWSER_EXECUTABLE selects a native browser instead.
const executablePath = process.env.BROWSER_EXECUTABLE || await chromium.executablePath();
const args = process.env.BROWSER_EXECUTABLE ? ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] : chromium.args;

// One item of each kind: plain, Saucer with artwork on both faces, layered, printable.
const views = [
  { route: '/docs/panels/plain-3u/', item: 'alumi-blanks-v1-3U-6hp', scenes: ['Back'] },
  { route: '/docs/panels/saucer/crystal-flow/', item: 'saucer2-crystal-flow-4hp', scenes: ['Front', 'Back'] },
  { route: '/docs/panels/art/coral-vault/', item: 'art-coral-vault', scenes: ['Exploded', 'Back'] },
  { route: '/docs/models/', item: 'blank-module-spacer-m3', scenes: [] },
];

async function withPage(name, options, run) {
  // The CI browser runs as a single process and exits with its context, so launch one per case.
  const browser = await playwright.launch({ executablePath, headless: true, args });
  try {
    const page = await (await browser.newContext(options)).newPage();
    const problems = [];
    page.on('pageerror', error => problems.push(`page error: ${error.message}`));
    page.on('console', message => { if (message.type() === 'error') problems.push(`console: ${message.text()}`); });
    page.on('response', response => { if (response.status() >= 400) problems.push(`${response.status()} ${response.url()}`); });
    await run(page);
    assert.deepEqual(problems, [], name);
    console.log(`PASS ${name}`);
  } catch (error) {
    throw new Error(`${name}: ${error.message}`, { cause: error });
  } finally {
    await browser.close();
  }
}

async function open(page, route) {
  assert.equal((await page.goto(base + route, { waitUntil: 'load' })).status(), 200, route);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `${route}: horizontal overflow`);
}

async function catalog(page, name) {
  const expected = JSON.stringify(items.map(item => item.id).sort());
  await open(page, '/docs/panels/');
  const card = page.locator('.catalog-item');
  const shown = () => page.locator('.catalog-item:visible').evaluateAll(cards => cards.map(c => c.dataset.item));
  assert.equal(JSON.stringify((await shown()).sort()), expected, 'every item is shown');
  assert.equal(await card.locator('h3 a').count(), items.length);
  await page.locator('#catalog-format').selectOption('1u');
  const oneU = await shown();
  assert(oneU.length > 0 && oneU.length < items.length && oneU.includes('alumi-3u-to-1u-v1'), '1U filter');
  await page.locator('#catalog-format').selectOption('3u');
  await page.locator('#catalog-hp').selectOption('4');
  await page.locator('#catalog-type').selectOption('saucer');
  const saucers = await shown();
  assert(saucers.length > 0 && saucers.every(id => /^saucer.*-4hp$/.test(id)), `combined filter: ${saucers}`);
  await page.screenshot({ path: `${out}/catalog-filtered-${name}.png` });
}

async function stage(page, name, { route, item, scenes }) {
  await open(page, route);
  const view = page.locator('.zcd-stage').filter({ has: page.locator('.zcd-stage__viewport') })
    .and(page.locator(`h3[id="${item}"] ~ * .zcd-stage, h3[id="${item}"] ~ .zcd-stage, h3[id="m3-spacer"] ~ * .zcd-stage`)).first();
  await view.scrollIntoViewIfNeeded();
  assert.equal(await page.locator('.zcd-stage canvas').count(), 0, 'no model starts by itself');
  await view.getByRole('button', { name: 'Load 3D view' }).click();
  await view.locator('.zcd-stage__cover').waitFor({ state: 'detached', timeout: 60000 });
  const surface = view.locator('.zcd-stage__viewport');
  await page.waitForTimeout(800);
  let before = await surface.screenshot();
  await view.screenshot({ path: `${out}/stage-${item}-${name}.png` });
  for (const scene of scenes) {
    await view.getByRole('button', { name: scene, exact: true }).first().click();
    await page.waitForTimeout(1200);
    const after = await surface.screenshot();
    assert(!before.equals(after), `${item}: ${scene} changed nothing`);
    await view.screenshot({ path: `${out}/stage-${item}-${scene.toLowerCase()}-${name}.png` });
    before = after;
  }
}

// Every stage definition and model that a page names is served.
await Promise.all(items.flatMap(item => [item.stage, ...item.models.map(m => m.model)]).map(async path => {
  const response = await fetch(`${base}/assets/models/panels/${path}`, { method: 'HEAD' });
  assert.equal(response.status, 200, path);
}));
console.log(`PASS ${items.length} items: stage definitions and models are served`);

const sizes = [['desktop', { width: 1440, height: 1000 }], ['phone', { width: 390, height: 844 }]];
const cases = sizes.flatMap(([size, viewport]) => ['light', 'dark'].map(colorScheme => ({
  name: `${size}-${colorScheme}`,
  options: { viewport, colorScheme, isMobile: size === 'phone', hasTouch: size === 'phone' },
})));
await Promise.all(cases.map(({ name, options }) => withPage(`${name}: catalog and filters`, options, page => catalog(page, name))));
// One 3D view at a time: software WebGL uses every core, so parallel browsers starve each other until screenshots time out.
for (const { name, options } of cases) {
  for (const view of views) await withPage(`${name}: ${view.item} loads and changes scene`, options, page => stage(page, name, view));
}
await withPage('catalog without JavaScript', { viewport: sizes[0][1], javaScriptEnabled: false }, page => catalog(page, 'no-js'));
