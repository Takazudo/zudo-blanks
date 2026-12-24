# Zudo Long Cat

Source, generator and evidence for seven reversible 3U 6HP blank panels. The
native projects are `panels/art-zudo-long-cat-*`.

| Panel | Front | Back |
| --- | --- | --- |
| god | 25M | 25M-06 |
| screw | 04C | 04C-01 |
| uneri | 03B | 03B-03 |
| drops | 22B | 22B-17 |
| earth | 21C | 21C-09 |
| stars | 27A | 27A-03 |
| crystal | 29C | 29C-09 |

## Contents

| Path | Role |
| --- | --- |
| `artwork/`, `reference/`, `manifest.json`, `approved-pairs.png`, `SHA256SUMS` | Approved input, byte for byte. Do not edit. |
| `manufacturing/policy.json` | Local limits for this series and the factory figures they were checked against |
| `manufacturing/adapted/` | The approved SVGs extended to the full board height |
| `manufacturing/adaptations.json` | Every correction, per board and face, with position and area |
| `scripts/` | Generator, verifier, comparison sheets and tests |
| `validation/` | `verification.json`, comparison sheets and detail crops |
| `packages/` | One Gerber and drill ZIP per board, with an index and checksums |
| `generated/` | Ignored working output |

## Regenerate

Python 3.13, Node 22 with Playwright Chromium, and Docker are needed. If Node
cannot resolve `playwright`, install it and set `NODE_PATH` to its `node_modules`. Set
`KICAD_CLI` to use a local KiCad 10 binary instead of the pinned image.

```sh
cd artwork-resources/zudo-long-cat
python -m venv /tmp/long-cat-venv && . /tmp/long-cat-venv/bin/activate
pip install -r scripts/requirements.txt
python scripts/build_boards.py      # native projects and the adaptation log
python scripts/verify.py            # DRC, export, CAM checks and packages
python scripts/sheets.py            # approved, adapted and CAM comparison sheets
cp generated/packages/* packages/   # publish a verified set
python -m unittest discover -s scripts
```

`build_boards.py` is deterministic: the same input gives the same bytes. KiCad
writes the export time into Gerber files, so package hashes change with each
export. `contentSha256` in the index leaves those lines out and stays stable.

## Conversion

1. `adapt.py` extends the frame from 1360 to 1499.17 artwork units, 40 above and
   99.17 below, at an unchanged 30/350 mm per unit. The approved proof is shorter
   than a 128.5 mm panel, so motifs continue into the new bands.
2. `svg_regions.py` resolves strokes, clips, masks and paint order into separate
   white and gold regions. Nothing hidden under later black paint survives.
3. `fabricate.py` applies the limits in the policy. Only features below a limit
   move. Separate gold shapes are trimmed apart, never joined.
4. `build_boards.py` writes native polygons. Outline, slots and stack-up header
   come from `panels/alumi-blanks-v1-3U-6hp`, never from artwork.
5. The back is reflected left to right once, in `fabricate.mirror`.

## Visible changes from the approved art

`manufacturing/adaptations.json` holds the full list. The main ones are:

- Top and bottom bands are new, as described above. Some fronts gain a small star,
  dot or quartz in the lower band.
- Rear corner circles marked display-only in the archive are removed. So is one
  star at the extreme top of the Screw back, where the rail slot sits.
- Artwork stops around each slot and at the board edge.
- Gold strokes thinner than 0.262 mm are raised to that width. Tapered rays keep
  their length with a constant-width core, so their tips are blunt.
- Black gaps under 0.25 mm inside a single gold shape are filled. This rounds
  acute corners in the Crystal facets, the crossings on God, Uneri and Drops, and
  the points where Stars meteor tails meet their sparks.
- On the Earth front, the black line between the two right-hand landmasses is
  widened to 0.26 mm so that they stay visibly divided.
- White hairlines about 0.1 mm wide between the Stars front meteor traces are left
  black. They are below the 0.15 mm silkscreen limit.
- Three strokes in 04C-01 have an invalid negative width in the source. Some
  browsers draw them as a hairline, but the approved picture does not show them.
  They are left out of the board and of the "Approved art" column in the sheets.

## Known appearance limit

The shared slot footprint opens the solder mask 0.4 mm beyond each slot. Artwork
copper stays outside that strip, so it cannot cover it with gold.
A narrow ring of bare laminate is therefore visible around each slot, mostly
under the screw head. The comparison sheets show it in green. Existing panels with this footprint behave the same.

## Open outside this repository

These are not claimed as passed:

- Supplier acceptance of decorative ENIG widths, narrow mask webs, 1:1 mask data
  and artwork registration. `policy.json` lists the questions.
- Confirmation that no thieving or balancing copper is added.
- Inspection of a manufactured sample, and a physical fit test in a 6HP rack space.
