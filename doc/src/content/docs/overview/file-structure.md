---
title: Repository Structure
sidebar_position: 3
---

- [`panels/`](https://github.com/Takazudo/zudo-blanks/tree/main/panels) contains the top-level project directories indexed by the [catalog](/docs/panels/). Simple projects hold one KiCad board; layered art and grouped lower sheets contain multiple boards and may have nested project directories.
- [`_3dp/`](https://github.com/Takazudo/zudo-blanks/tree/main/_3dp) holds printable accessory projects outside the panel inventory. The [M3 spacer](/docs/models/#m3-spacer) is published byte-for-byte from this directory.
- [`artwork-resources/pcb-art/preview-source`](https://github.com/Takazudo/zudo-blanks/tree/main/artwork-resources/pcb-art/preview-source) holds the frozen Revision 5 visual geometry and interactive viewer sources.
- [`artwork-resources/pcb-art/manufacturing`](https://github.com/Takazudo/zudo-blanks/tree/main/artwork-resources/pcb-art/manufacturing) holds the fabrication policy, indexed corrections, local validation, native/CAM and package records.
- [`artwork-resources/pcb-art/resources`](https://github.com/Takazudo/zudo-blanks/tree/main/artwork-resources/pcb-art/resources) holds comparison images, review inputs and order planning sources.
- [`artwork-resources/zudo-long-cat`](https://github.com/Takazudo/zudo-blanks/tree/main/artwork-resources/zudo-long-cat) holds the approved artwork, generator, manufacturing policy and checks for the [Zudo Long Cat](/docs/panels/art/zudo-long-cat/) panels.
- [`footprints/`](https://github.com/Takazudo/zudo-blanks/tree/main/footprints) and [`symbols/`](https://github.com/Takazudo/zudo-blanks/tree/main/symbols) hold shared KiCad libraries.
- [`orders/`](https://github.com/Takazudo/zudo-blanks/tree/main/orders) holds one folder per factory order with the exact files sent to the factory. [`2026-10-10--four-art-series`](https://github.com/Takazudo/zudo-blanks/tree/main/orders/2026-10-10--four-art-series) is the frozen completed order with its completion report and provenance. Generators and original native designs remain in the source directories above.
- `doc/` is the zudo-doc site. Its `public/assets` tree stages web copies from the canonical source data.
- [`.claude/skills/panel-preview`](https://github.com/Takazudo/zudo-blanks/tree/main/.claude/skills/panel-preview) documents preview maintenance for future panels.
- [`circuit/`](https://github.com/Takazudo/zudo-blanks/tree/main/circuit) holds the agent workflow, the check guide and the list of files published on the site. `circuit.config.ts` configures the zudo-circuit-doc commands.
- [`.claude/skills/component-spec-audit`](https://github.com/Takazudo/zudo-blanks/tree/main/.claude/skills/component-spec-audit) and [`circuit-spec-integration`](https://github.com/Takazudo/zudo-blanks/tree/main/.claude/skills/circuit-spec-integration) hold the component evidence. It is empty because panels have no components.
- `package.json`, `pnpm-workspace.yaml` and `pnpm-lock.yaml` at the root define one workspace with `doc/`. Run `pnpm install`, `pnpm dev` and `pnpm check` from the root.

[Panel inventory](/docs/panels/) · [Source of truth](/docs/guides/engineering/source-of-truth/)

## Original art import and file roles

The original PCB art manifest has 52 board IDs: the historical 43-board five-design selection plus nine standard Kumiko alternatives. These counts describe that import, not the whole current panel inventory. [IMPORT_MANIFEST.json](https://github.com/Takazudo/zudo-blanks/blob/main/artwork-resources/pcb-art/IMPORT_MANIFEST.json) preserves imported, transformed, deduplicated and omitted source paths.

`preview-source/src/designs`, `build_common.py` and `finish_policy.py` hold editable design inputs. `pcb/manifest.json` and `manifest.csv` preserve IDs, layers and finishes. `resources/reference` holds original references; `validation` and `reports` hold compact geometry/export evidence; `tools` contains local review helpers. Historical `resources/order` inputs are distinct from the completed archive.

The current site stages a deliberate selection of images, inspection vectors and mechanical models. Other files are external repository downloads; it does not copy or index the entire order archive. Generated vector outputs and local review exports stay ignored.
