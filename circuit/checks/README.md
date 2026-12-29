# Checks

Report the real output of a check, including `SCOPE:` and `SKIP:` lines. A skipped check has not passed.

| Command | Shows | Does not show |
| --- | --- | --- |
| `pnpm circuit:check` | The component evidence files are well formed. With no components, they are correctly empty | Anything about a panel, its geometry or its fabrication files |
| `pnpm exec zudo-circuit-doc check` | The committed component pages and `circuit/generated/preflight.json` match the evidence | Anything about the built site |
| `pnpm exec zudo-circuit-doc check-built` | The built component pages match the publication selection | How the pages look |
| `pnpm exec zudo-circuit-doc scan` | No withheld value reached the site, and every restricted file in `doc/public/` is in `circuit/publication/assets.json` | That a listed reason is true. Review it |
| `node circuit/checks/model-stage.mjs` | The 3D view on the About page loads on request, draws and turns at desktop and phone width, light and dark, without console errors | That a model matches its native board |
| `cd doc && pnpm check:content` | Panel inventory, family pages, previews and the catalog match `panels/` and the model manifest | Manufacturing readiness |

`model-stage.mjs` needs the built site running, for example with `pnpm --dir doc preview`. It uses the same browser settings as `doc/scripts/check-browser.mjs`: `BROWSER_BASE`, `BROWSER_OUTPUT` and `BROWSER_EXECUTABLE`.

`link-allowlist.txt` holds the one source link that cannot resolve before a build. The built-site link check still covers it.

Exit codes of `zudo-circuit-doc`: `0` pass, `1` failed, `2` usage or configuration error, `4` not run because an optional tool is missing.
