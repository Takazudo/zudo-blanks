// Chromium rasterizes SVG files on white: node rasterize.mjs <width> <height> <svg>...
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT ?? "playwright");
const [width, height, ...files] = process.argv.slice(2);
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: Number(width), height: Number(height) } });
for (const file of files) {
  await page.goto(pathToFileURL(file).href);
  await page.screenshot({ path: `${file}.png` });
}
await browser.close();
