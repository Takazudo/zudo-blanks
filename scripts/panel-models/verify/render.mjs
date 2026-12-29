// Draws models with the documentation's own viewer engine in Chromium.
//   node render.mjs <modules> <out> <plan.json>
// <modules> holds @takazudo/zudo-model-stage and three. The plan is a list of
// { item, name, board?, side?, mm?, scene? }: a straight-on orthographic view of
// one board face at a known scale, or a scene of the stage definition.
import { createServer } from "node:http";
import { readFile, writeFile, mkdir } from "node:fs/promises";
import { createRequire } from "node:module";
import { extname, join, normalize, resolve } from "node:path";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT ?? "playwright");
const [modules, out, planFile] = process.argv.slice(2).map((p) => resolve(p));
const models = resolve(import.meta.dirname, "../../../doc/public/assets/models/panels");
const plan = JSON.parse(await readFile(planFile, "utf8"));
const types = { ".js": "text/javascript", ".json": "application/json", ".html": "text/html" };

const page_html = `<!doctype html><meta charset="utf-8"><style>html,body{margin:0}#stage{width:100vw;height:100vh}</style>
<script type="importmap">{"imports":{"@takazudo/zudo-model-stage":"/modules/@takazudo/zudo-model-stage/lib/index.js",
"@takazudo/zudo-model-stage/engine":"/modules/@takazudo/zudo-model-stage/lib/engine.js",
"three":"/modules/three/build/three.module.js","three/addons/":"/modules/three/examples/jsm/"}}</script><div id="stage"></div>`;

const server = createServer(async (request, response) => {
  const path = decodeURIComponent(new URL(request.url, "http://x").pathname);
  try {
    if (path === "/") return void response.writeHead(200, { "content-type": "text/html" }).end(page_html);
    const [root, rest] = path.startsWith("/modules/") ? [modules, path.slice(9)] : [models, path.slice(8)];
    const file = normalize(join(root, rest));
    if (!file.startsWith(root)) throw new Error("outside");
    const body = await readFile(file);
    response.writeHead(200, { "content-type": types[extname(file)] ?? "application/octet-stream" }).end(body);
  } catch {
    response.writeHead(404).end();
  }
});
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const base = `http://127.0.0.1:${server.address().port}`;
await mkdir(out, { recursive: true });
const browser = await chromium.launch();
const problems = [];
try {
  for (const shot of plan) {
    const page = await browser.newPage({ viewport: { width: shot.width ?? 900, height: shot.height ?? 1100 }, deviceScaleFactor: 1 });
    page.on("console", (m) => ["error", "warning"].includes(m.type()) && !/GL Driver Message|favicon|WebGL-/.test(m.text()) && problems.push(`${shot.name}: ${m.text()}`));
    page.on("pageerror", (e) => problems.push(`${shot.name}: ${e.message}`));
    await page.goto(base);
    await page.evaluate(async (shot) => {
      const { applyScene, initialState, parseStageDefinition } = await import("@takazudo/zudo-model-stage");
      const { createStage } = await import("@takazudo/zudo-model-stage/engine");
      const at = `/models/${shot.item}/`;
      const definition = parseStageDefinition(await (await fetch(`${at}${shot.item}.stage.json`)).json());
      const placed = { ...definition, sources: definition.sources.map((s) => ({ ...s, url: at + s.url })) };
      let state = { ...initialState(placed), shadow: false };
      if (shot.scene) state = applyScene(state, placed, placed.scenes.find((s) => s.id === shot.scene));
      else {
        state = { ...state, projection: "orthographic", background: "#ff00ff" };
        if (shot.board) state.layers = Object.fromEntries(placed.layers.map((l) => [l.id, l.id === shot.board ? "show" : "hide"]));
      }
      const stage = await createStage(document.querySelector("#stage"), { definition: placed, state, reducedMotion: true });
      if (shot.scene) stage.goTo(placed.scenes.find((s) => s.id === shot.scene).view);
      else {
        const source = placed.sources.find((s) => s.id === (shot.board ?? placed.sources[0].id));
        stage.setCamera({ target: source.position ?? [0, 0, 0], azimuth: shot.side === "back" ? Math.PI : 0, elevation: 0, height: shot.mm });
      }
      await new Promise((done) => setTimeout(done, 400));
    }, shot);
    await writeFile(join(out, `${shot.name}.png`), await page.screenshot());
    await page.close();
  }
} finally {
  await browser.close();
  server.close();
}
if (problems.length > 0) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log(`${plan.length} views rendered without console errors`);
