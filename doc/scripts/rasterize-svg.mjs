/**
 * Rasterize SVG files with Chromium: node rasterize-svg.mjs jobs.json
 * Each job is {in, out, width, height, scale}; one file has one scale. Like check-browser.mjs, this uses the PCB
 * preview toolchain; set BROWSER_EXECUTABLE on hosts that cannot run its Linux
 * Chromium, such as macOS.
 */
import { createRequire } from 'node:module';
import { readFile } from 'node:fs/promises';
const require = createRequire(new URL('../../artwork-resources/pcb-art/preview-source/package.json', import.meta.url));
const { chromium: pw } = require('playwright');
const jobs = JSON.parse(await readFile(process.argv[2], 'utf8'));
const custom = process.env.BROWSER_EXECUTABLE;
const chromiumModule = custom ? null : require('@sparticuz/chromium');
const chromium = chromiumModule?.default || chromiumModule;
const browser = await pw.launch(custom
  ? { executablePath: custom }
  : { executablePath: await chromium.executablePath(), args: chromium.args });
try {
  // One reused page: the toolchain's single-process Chromium exits when a page closes.
  const page = await browser.newPage({ deviceScaleFactor: jobs[0].scale });
  for (const job of jobs) {
    await page.setViewportSize({ width: job.width, height: job.height });
    await page.setContent(`<style>*{margin:0}svg{display:block}</style>${await readFile(job.in, 'utf8')}`);
    await page.screenshot({ path: job.out });
  }
} finally {
  await browser.close();
}
