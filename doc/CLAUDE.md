# doc/ — zudo-doc documentation

Use Node 26.15+, pinned pnpm 10.28.1, and the lockfile at the repository root. The
installed packages are `@takazudo/zudo-circuit-doc` 0.7.1, `@takazudo/zudo-doc` and
`@takazudo/zudo-doc-history-server` 19.3.1, with `@takazudo/zfb`, `@takazudo/zfb-runtime`, `@takazudo/zfb-md-wasm`, and
`@takazudo/zfb-adapter-cloudflare` 10.2.0. All content is English. The site root
is `/`; documentation routes retain `/docs/`.

Write pages in `src/content/docs/`. The five main sections are panels, models,
manufacturing, guides, and overview. Each directory has a meaningful `index.mdx`.
Use filesystem ancestry and the native Broader Tree; preserve contributor and
archive navigation. Use relative MDX links and add compatibility mappings whenever
moving a published page. Keep useful editorial prose outside generated regions.

Use native MDX/HTML and authored CSS. Intrinsic markup uses `class`, not
`className`. `src/chrome-bindings.tsx` registers the zudo-circuit-doc components, so
`<ModelStage>` works in any `.mdx` page with no import. `pages/lib/_circuit-doc-islands.ts`
registers their islands. The docs route merges those bindings with its own history
override: keep both.
Keep released CSS layers, package-base tsconfig and route seams, and
`DocHistoryBoundary` integration. The native filesystem hierarchy stays in
place; no custom sidebar definition is configured.

Project Claude resources are generated from repository instructions and skills by
`docSources` into the gitignored `src/content/docs/claude/`; do not edit those
generated pages or publish machine-global skills. Keep
history, comparison and generated history JSON; leave history-skip variables unset.
`scripts/reconcile-history.mjs` restores original dates and canonical revisions
for pages moved across content roots, using the published history API and
`data/route-migration.json`. Remove that helper only after a published upstream
fix passes the same original-date and History/Compare checks.

`pnpm check:content` verifies fast metadata/content drift. `pnpm check:accessories`
checks printable sources under `_3dp/` separately from the panel inventory.
Supported files (`.3mf`, `.stl`, `.step`, `.stp`, `.fcstd`) need a download
mapping in `scripts/stage_viewers.mjs` or a reasoned exclusion. Preview generation
from native KiCad sources is separate; builds reuse committed images. Canonical
viewer HTML lives under `/viewers/`, outside automatic asset-to-file-detail
rewriting. Keep local model indexing selected and deliberate; never copy the
frozen order archive wholesale into public assets.

`src/content/docs/components/` is generated and stays empty of records: panels are not
components. Never edit it. Every restricted file under `public/` (CAD, mesh, SVG, CSV,
JSON) needs an entry with a reason in `../circuit/publication/assets.json`.

See [OPERATIONS.md](OPERATIONS.md) for the complete source/built verification
sequence, full-history CI, local Wrangler review, route compatibility and
separately authorized production activation. Cloudflare root hosting is prepared
and credential-free validation covers the Worker. Production activation and the
old-host cutover remain a later authorized operation. No deployment, DNS change
or archive regeneration is implied by documentation maintenance.
