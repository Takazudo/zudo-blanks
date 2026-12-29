# zudo-pcb-gen trial

**This is a trial, not a source of panels.** Nothing here replaces a board in
`panels/`, and nothing here is meant for fabrication. The generated boards
carry two dummy test pads and have no mounting slots.

It records an attempt on 2026-12-29 to make blank panels with
[zudo-pcb-gen](https://github.com/Takazudo/zudo-pcb-gen), which is still in
development, at revision
[`ebe1589`](https://github.com/Takazudo/zudo-pcb-gen/tree/ebe1589).

## Result

zudo-pcb-gen cannot make a blank panel yet. It can produce the correct 3U 6HP
rectangle, but only around a circuit, and it has no holes and no artwork. Its
viewer opens our existing boards and draws their outlines, cutouts and slots
correctly, but leaves out all the artwork.

### Authoring

| Case | Result | Report |
| --- | --- | --- |
| Plain 3U 6HP blank, no parts | Rejected. A board needs at least one part. | [#67][67] |
| Same outline with a dummy circuit ([plain-outline](plain-outline/)) | Works. KiCad DRC finds nothing. | |
| Two non-plated slots, 10.28 x 3.2 mm | Rejected. There is no field for holes. | [#67][67] |
| Copper, mask or silkscreen artwork | Rejected. Only orthogonal copper tracks on a net are accepted. | [#68][68] |
| Two-sided panel ([stack](stack/), `front`) | Tracks and vias on both sides work. Back artwork and back parts are rejected. | [#68][68] |
| Layered stack ([stack](stack/)) | Works for two rectangles that each have a dummy circuit. A partless layer is rejected. | [#67][67] |
| Save the KiCad files | No CLI command. [export.mjs](export.mjs) uses an internal entry point. | [#69][69] |

### Existing boards in the viewer

Boards were opened read-only and were not changed.

| Board | 3D view | Copper view |
| --- | --- | --- |
| `alumi-blanks-v1-3U-6hp` | 30 x 128.5 mm, 2 slots, correct | Nothing to show, correct |
| `alumi-3u-to-1u-v1` | Outline, window and 6 slots, correct | Nothing to show, correct |
| `zb-side-frame-7u` | Outline and all cutouts, correct | Nothing to show, correct |
| `saucer1-slow-wave-4hp` | Outline and 2 slots. Artwork missing with no notice ([#65][65]). A part placeholder sits in each plated slot ([#66][66]). | Slot pads only. Copper artwork missing with no notice ([#65][65]). |
| `art-fault-line` L01 | Outline, central opening and 8 holes. Artwork missing with no notice ([#65][65]). | Refused. The file is 8.2 MB and the documented limit is 4 MiB. |

### Compared with the committed 6HP board

| | `panels/alumi-blanks-v1-3U-6hp` | Generated `plain-outline` |
| --- | --- | --- |
| Outline | 0,0 to 30,128.5 mm | the same |
| Thickness | 1.6 mm | 1.6 mm |
| Slots | 2 non-plated at 10.16,3 and 19.84,125.5 mm | none |
| Copper | none | 2 test pads and 1 track |
| Layers | 2 copper, all standard and User.1 to User.9 | 2 copper, paste, silkscreen, mask, Edge.Cuts, F.Fab |
| File format | 20260206 (KiCad 10) | 20240108 (KiCad 8), opens in KiCad 10 |
| KiCad 10.0.9 DRC, all severities | 0 errors, 2 warnings that the `zudo-blanks` footprint library was not configured in the test container | 0 findings, schematic parity included |

### Other problems found

- [#64][64]: the copper view reports an open net when a copper polygon joins the pads.
- [#20 comment][20]: `--strict` accepts copper that is not connected to its net, which KiCad reports as an error, and some error messages do not name the field.

## Run it again

Use Node 24 and npm 11. Work outside both checkouts.

1. In a zudo-pcb-gen checkout at `ebe1589`, run `npm ci --ignore-scripts` and
   `node tools/pack-project.mjs`. Follow its `docs/getting-started.md` to
   create and install the `demo` project.
2. Set `ZPG` to the absolute path of `demo/node_modules/@takazudo/zudo-pcb-gen`.
3. From this directory:

```sh
(cd plain-outline && node "$ZPG/cli/main.mjs" validate --strict)
(cd stack && node "$ZPG/cli/main.mjs" validate --strict)
out="$(mktemp -d)"
node export.mjs "$ZPG" plain-outline "$out/plain-outline"
node export.mjs "$ZPG" stack "$out/stack"
kicad-cli pcb drc --severity-all --schematic-parity --exit-code-violations \
  -o "$out/drc.txt" "$out/plain-outline/front/front.kicad_pcb"
```

Both validations print `valid` and exit 0. DRC exits 0 for `plain-outline/front`,
`stack/front` and `stack/rear`. The trial used Node 24.24.0 and the
`kicad/kicad:10.0.9` image. Do not commit the exported boards.

[20]: https://github.com/Takazudo/zudo-pcb-gen/issues/20#issuecomment-8201903089
[64]: https://github.com/Takazudo/zudo-pcb-gen/issues/64
[65]: https://github.com/Takazudo/zudo-pcb-gen/issues/65
[66]: https://github.com/Takazudo/zudo-pcb-gen/issues/66
[67]: https://github.com/Takazudo/zudo-pcb-gen/issues/67
[68]: https://github.com/Takazudo/zudo-pcb-gen/issues/68
[69]: https://github.com/Takazudo/zudo-pcb-gen/issues/69
