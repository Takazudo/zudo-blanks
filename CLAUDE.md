# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a hardware project for designing blank panels for modular synthesizers. Unlike circuit-based projects, this contains **no electronic components, no BOM, no circuit design** - just blank PCB panels with mounting holes and optional silkscreen artwork. The panels are designed for manufacturing via JLCPCB.

## Workflow

Read [circuit/WORKFLOW.md](circuit/WORKFLOW.md) first. It is the working agreement for
panel work, published files and 3D models. Panels are not electronic components: keep
them in `panels/`, and never invent a part number or component record for one. Never
hand-edit `doc/src/content/docs/components/` or `circuit/generated/`; run
`pnpm circuit:generate`.

## Documentation delivery

The documentation uses published zudo-circuit-doc 0.7.1, zudo-doc 19.3.1, zfb 10.2.0, and the Cloudflare
Workers Static Assets adapter. Its URL is https://zudo-blanks.zudolab.dev
with base `/`. **A merge to `main` publishes the site** through
`.github/workflows/deploy.yml`; put `[skip deploy]` in the merge commit message to
merge without publishing. Pull request validation (`.github/workflows/docs.yml`) is
credential-free. The old-host cutover remains a separate authorized operation. See
`doc/OPERATIONS.md`.

## Repository Structure

For the full file structure documentation, see `/doc/src/content/docs/overview/file-structure.md`.

### Key Directories
- `/panels/` - **All KiCad panel projects** (flat structure, one dir per panel)
- `/_3dp/` - **Printable accessory projects**, outside the panel inventory
  - `alumi-blanks-v1-{format}-{hp}/` - Plain aluminum blank panels
  - `art-{name}/` - Decorated art panels
  - `saucer{N}-{design}-{hp}/` - Saucer series panels
- `/footprints/` - **Shared KiCad footprint library**
- `/symbols/` - **Shared KiCad symbol library** (minimal)
- `/artwork-resources/` - **Source artwork files** (AI, SVG)
  - `zudo-long-cat/` - Approved art, board generator and checks for the two-sided `art-zudo-long-cat-*` panels
- `/orders/` - **Factory orders**, one folder per order (`{date}--{name}/`); read `orders/README.md` first. Files of a placed order are frozen
- `/doc/` - **zudo-doc documentation site**
- `/__inbox/` - **Temporary files** (gitignored)
- `/circuit/`, `/circuit.config.ts` - **zudo-circuit-doc** workflow, checks and published-file list
- `/package.json`, `/pnpm-workspace.yaml`, `/pnpm-lock.yaml` - Workspace root; `doc/` is its only package

## Documentation Language

**All documentation must be written in English.** This includes:
- Technical specifications
- README files
- Code comments
- Commit messages

Use English for all text to ensure international accessibility and collaboration.

## URL Reference Guidelines

Local documentation runs at `http://localhost:4321/`. Read corresponding source
files rather than fetching a user's localhost URL. `/docs/panels/` maps to
`doc/src/content/docs/panels/index.mdx`; the homepage uses package-owned home
components. Historical `/pj/zblanks/` URLs belong to the old host and compatibility
mapping, never a new asset prefix.

## File Types

- `.md` files contain technical specifications in text format
- `.kicad_pro` - KiCad project configuration file
- `.kicad_sch` - KiCad schematic files
- `.kicad_pcb` - KiCad PCB layout files
- `.kicad_mod` - KiCad footprint files (physical component pads)
- `.kicad_sym` - KiCad symbol library files (schematic symbols)
- `fp-lib-table` - Footprint library configuration
- `sym-lib-table` - Symbol library configuration
- Documentation code requires `pnpm check`, link checks, and a static build under `doc/`

## Directory-Scoped CLAUDE.md Files

Subdirectories with their own conventions have dedicated CLAUDE.md files:
- `/doc/CLAUDE.md` - zudo-doc navigation structure, adding pages, dev commands
- `/footprints/CLAUDE.md` - Footprint file organization, SVG export workflow
