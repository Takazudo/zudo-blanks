# Panel models

Makes one 3D model for every panel, plus the printable spacer, and the data `<ModelStage>` needs to show it.

Output: `doc/public/assets/models/panels/`

- `<item>/<item>.glb`, or `<item>/L01.glb` onward for a layered design, front board first
- `<item>/<item>.stage.json`: the stage definition to pass to `<ModelStage src>`
- `manifest.json`: native source, SHA-256, size in millimetres, holes, file sizes, and where each colour comes from

The models illustrate the boards. They are not manufacturing data.

## Commands

```bash
# After a native board changes. Needs Docker and requirements.txt.
bash scripts/panel-models/run.sh                      # everything
bash scripts/panel-models/run.sh --only art-ufo-v2    # one item

# Checks. No KiCad, no packages.
python3 scripts/panel-models/check.py                 # every item has a current model
python3 scripts/panel-models/test_models.py           # sizes, holes and stacking against the native boards
node --test scripts/panel-models/stages.test.mjs      # stage definitions, after pnpm install
```

`verify/compare.py` renders one item of each kind in Chromium and compares both faces with a separate
KiCad plot. Run it after changing how artwork or geometry is made. It needs Docker, Playwright and a
`node_modules` folder that holds `@takazudo/zudo-model-stage` and `three`.

## How a model is made

1. KiCad, in the pinned container, gives the outline, the drills and one plot per artwork layer.
2. The outline is thinned to within 0.01 mm. Drills keep every point. The result becomes a solid 1.6 mm board.
3. Copper, mask and silkscreen plots become one texture per face. A face without artwork gets a plain colour.
4. Both faces use the plot as KiCad draws it, seen from the front. The back is mirrored only by being looked at from behind.

Coordinates are millimetres from the centre of the board, +X right, +Y up, +Z front. Nodes are named
`<board>~front`, `~back`, `~edge` and `~plating`, where `<board>` is `panel` or `L01`, `L02` and so on.

## Colours

A colour comes from the native board's stackup or from the project README named in `config.json`. Where
neither records one, the model uses a neutral colour and the manifest says `"illustrative": true`. The
exact shades, and the slightly lighter tone of copper under mask, are always illustrative.

## Adding a panel

A directory with one native board needs only its family in `doc/data/panel-pages.json`. A directory with
several boards also needs a `stacks` or `exclusions` entry in `config.json`. Then run `run.sh`.
