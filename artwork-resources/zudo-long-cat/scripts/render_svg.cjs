// Render SVG files with Chromium: node render_svg.cjs jobs.json
// Each job is {in, out, w, h, scale}. Playwright must be resolvable.
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const jobs = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const worker = async () => {
    for (let job; (job = jobs.shift());) {
      const page = await browser.newPage({ viewport: { width: job.w, height: job.h }, deviceScaleFactor: job.scale || 1 });
      const data = fs.readFileSync(job.in).toString('base64');
      await page.setContent(`<style>*{margin:0}img{display:block;width:${job.w}px;height:${job.h}px}</style><img src="data:image/svg+xml;base64,${data}">`);
      await page.waitForFunction(() => document.images[0].complete && document.images[0].naturalWidth > 0);
      await page.screenshot({ path: job.out });
      await page.close();
    }
  };
  await Promise.all([worker(), worker(), worker(), worker()]);
  await browser.close();
})().catch((error) => { console.error(error); process.exit(1); });
