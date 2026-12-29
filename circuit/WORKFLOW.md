# Workflow

The working agreement for agents in this repository. It is adapted from the
`create-zudo-circuit-doc` 0.2.4 template. This project makes blank panels, so panel work comes
first and the component workflows apply only if a design ever gains a real part.

## Panels are not components

A panel is a bare board. It has no manufacturer part number, order code, datasheet or pins.

- Panels stay in `panels/` and in their own catalog under `/docs/panels/`.
- The component inventory, integration rules and publication selection stay empty.
- Never invent a part number or a component record to describe a panel, spacer or screw.
- `cad.enabled` is `false`, so the checks skip symbols and footprints. They say nothing about a panel's geometry.

## Shared entry

1. Read the [project overview](../doc/src/content/docs/overview/project-overview.md), [next actions](../doc/src/content/docs/overview/next-actions.mdx) and [decisions](../doc/src/content/docs/overview/decisions.mdx).
2. Read the README of the panel or folder you will touch.
3. Run `pnpm circuit:check` and `cd doc && pnpm check:content` before editing. Note what already fails.

## Panel work

| Task | Follow |
| --- | --- |
| Add, change or remove a panel | [panel-preview skill](../.claude/skills/panel-preview/SKILL.md) |
| Edit a board in KiCad | [KiCad workflow](../doc/src/content/docs/guides/how-to/kicad-workflow.md) |
| Decide which file is authoritative | [Source of truth](../doc/src/content/docs/guides/engineering/source-of-truth.mdx) |
| Change the documentation site | [doc/CLAUDE.md](../doc/CLAUDE.md) and [doc/OPERATIONS.md](../doc/OPERATIONS.md) |

Native boards, fabrication files and order archives do not change as a side effect of documentation work.

## Publish a file or a 3D model

Everything under `doc/public/` is public once the site is built.

1. Put the file under `doc/public/`. Files copied from elsewhere in the repository go through `doc/scripts/stage_viewers.mjs`, so the copy is checked against its original.
2. If its type is restricted (CAD, mesh, vector, CSV, JSON or archive), add its exact path and a true reason to `publication/assets.json`. A stage definition and its models each need an entry.
3. Show a `.glb`, `.stl` or `.wrl` model with `<ModelStage src="/assets/models/NAME.stl" title="..." />`. No import is needed. Use `load="click"` for large files and for pages with several models, and give each viewer a unique `id`.
4. Build, then run `pnpm check:site`.

A rendered model is a picture of the design. It is not evidence of fit or of manufacturing readiness.

## Component workflows

Use these only for an exact purchasable part with electrical or pin data. The generated pages and the two evidence skills refer to them by letter.

- **Workflow B, add or replace a component:** follow [the new-component checklist](../.claude/skills/component-spec-audit/references/new-component-workflow.md).
- **Workflow C, find or download a source:** keep working copies in the ignored `.circuit-cache/sources/`. Prefer the manufacturer's document, check that the bytes are a PDF for the exact part, and record URL, date, revision and SHA-256 in the owner's `sources.json`. If it cannot be obtained, record `SOURCE UNAVAILABLE`. Never fill the gap from memory.
- **Workflow D, obtain CAD:** enable `cad` in `circuit.config.ts` first. Record each asset with [the receipt template](./templates/cad-asset-receipt.json).

The [full upstream workflow](https://zudo-circuit-doc.zudolab.dev/docs/workflows/seven-workflows/) covers specification checks, bench results and design changes.

## Who owns what

| Path | Edit by hand? |
| --- | --- |
| `circuit.config.ts`, `circuit/WORKFLOW.md`, `circuit/checks/`, `circuit/publication/` | Yes, as a reviewed change |
| `.claude/skills/component-spec-audit/`, `.claude/skills/circuit-spec-integration/` | Yes, only with real component evidence |
| `doc/src/content/docs/components/`, `circuit/generated/` | Never. Run `pnpm circuit:generate` |

## Commands

Run these from the repository root.

| Command | Does |
| --- | --- |
| `pnpm dev` | Start the site at `http://localhost:4321/` |
| `pnpm circuit:check` | Validate the evidence files |
| `pnpm check` | Check evidence, generated pages and the site source |
| `pnpm build` | Regenerate the component pages and build the site |
| `pnpm check:site` | Check the built site: component pages, publication scan and links |
| `pnpm circuit:doctor` | Report required and optional tools |

`doc/OPERATIONS.md` has the complete sequence that CI runs. What each check proves is in [checks/README.md](./checks/README.md).

## Report

Finish with what changed, which checks ran and their real results, including `SCOPE:` and `SKIP:` lines, and what is still open. Update next actions when the project state changes.
