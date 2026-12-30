import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import test from 'node:test';
import { checkDeployed } from './check-deployed.mjs';

const files = { 'assets/a.step': { sha256: createHash('sha256').update('model').digest('hex') } };
const site = overrides => {
  const pages = { '/': [200, 'Browse panels'], '/docs/panels/': [200, 'Plain'], '/docs/models/': [200, 'Strip Mine'], '/assets/a.step': [200, 'model'], ...overrides };
  return async url => {
    const [status, body] = pages[url.pathname] ?? [404, 'Page not found'];
    return new Response(body, { status });
  };
};
const run = overrides => checkDeployed('https://example.test', files, site(overrides));

test('accepts a site that matches the build', () => run());
test('rejects an old or altered file', () => assert.rejects(run({ '/assets/a.step': [200, 'old'] }), /Bytes differ/));
test('rejects a missing file', () => assert.rejects(run({ '/assets/a.step': [404, 'Page not found'] })));
test('rejects a page without its content', () => assert.rejects(run({ '/': [200, 'Parked'] }), /Missing content/));
test('rejects a 200 fallback for unknown pages', () => assert.rejects(run({ '/missing-page-for-verification/': [200, 'Page not found'] }), /real 404/));
