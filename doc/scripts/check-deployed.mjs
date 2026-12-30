// Compare a deployed site with the local build: pages, a real 404, and the
// SHA-256 of every mechanical/viewer file in the manifest. HTML is only checked for
// status, because Cloudflare zone features may rewrite it on the way out.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { setTimeout as sleep } from 'node:timers/promises';
import { pathToFileURL } from 'node:url';

export async function checkDeployed(base, files, request = fetch) {
  const get = (path, redirect = 'manual') => request(new URL(path, base), {
    redirect,
    headers: { 'cache-control': 'no-cache' },
    signal: AbortSignal.timeout(30_000),
  });
  for (const [path, words] of [['/', 'Browse panels'], ['/docs/panels/', 'Plain'], ['/docs/models/', 'Strip Mine']]) {
    const response = await get(path);
    assert.equal(response.status, 200, path);
    assert((await response.text()).includes(words), `Missing content: ${path} (${words})`);
  }
  const missing = await get('/missing-page-for-verification/');
  assert.equal(missing.status, 404, 'Unknown page must be a real 404');
  assert((await missing.text()).includes('Page not found'), 'Unstyled 404');
  const queue = Object.entries(files);
  await Promise.all(Array.from({ length: 8 }, async () => {
    for (let item = queue.shift(); item; item = queue.shift()) {
      const [name, expected] = item;
      const response = await get(`/${name}`, 'follow');
      assert.equal(response.status, 200, name);
      const bytes = Buffer.from(await response.arrayBuffer());
      if (name.endsWith('.html')) continue;
      assert.equal(createHash('sha256').update(bytes).digest('hex'), expected.sha256, `Bytes differ: ${name}`);
    }
  }));
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const base = process.argv[2];
  assert(base, 'Usage: check-deployed.mjs <origin>');
  const { files } = JSON.parse(await readFile(new URL('../public/viewers/manifest.json', import.meta.url), 'utf8'));
  // A new hostname, its certificate and edge propagation can take a few minutes.
  const deadline = Date.now() + 10 * 60_000;
  for (;;) {
    try {
      await checkDeployed(base, files);
      console.log(`PASS ${base}: pages, 404 and ${Object.keys(files).length} files verified`);
      break;
    } catch (error) {
      if (Date.now() > deadline) throw error;
      console.log(`Not ready: ${error.cause?.code ?? error.message}. Retrying in 15 seconds.`);
      await sleep(15_000);
    }
  }
}
