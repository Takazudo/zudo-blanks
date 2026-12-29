#!/usr/bin/env python3
"""Compare rendered faces with KiCad's own layer plots.

The reference is a second, separate plot: KiCad mirrors the back layers itself
(--mirror) and Chromium rasterizes them. The models use neither.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from inventory import MANIFEST, ROOT  # noqa: E402

# One of each kind the issue names. The faces of a stack are those of its first board.
CASES = {"alumi-blanks-v1-3U-6hp": "plain", "zb-side-frame-7u": "frame", "alumi-3u-to-1u-v1": "adapter",
         "saucer1-slow-wave-4hp": "Saucer", "saucer2-crystal-flow-4hp": "two-sided", "art-coral-vault": "layered"}
WIDTH, HEIGHT = 1800, 2200
MARGIN = 1.04
KEY = np.array([255, 0, 255])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modules", required=True, help="node_modules with @takazudo/zudo-model-stage and three")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--items", nargs="*", default=list(CASES))
    args = parser.parse_args()
    out = args.out.resolve()
    plots = out / "plots"
    plots.mkdir(parents=True, exist_ok=True)
    plots.chmod(0o777)
    manifest = {i["id"]: i for i in json.loads(MANIFEST.read_text())["items"]}
    pins = dict(line.split("=", 1) for line in (HERE.parent / "pin.env").read_text().splitlines() if "=" in line)

    shots, script = [], []
    for item in args.items:
        entry = manifest[item]
        board = entry["models"][0]
        width, height, _ = board["dimensionsMm"]
        mm = max(height, width * HEIGHT / WIDTH) * MARGIN
        for side in ("front", "back"):
            shots.append({"item": item, "name": f"{item}--{side}", "side": side, "mm": mm, "width": WIDTH, "height": HEIGHT,
                          **({"board": "L01"} if entry["kind"] == "layered" else {})})
            letter = side[0].upper()
            script.append(f"(kicad-cli pcb export svg --mode-multi --page-size-mode 0 --exclude-drawing-sheet --black-and-white --drill-shape-opt 0 "
                          f"{'--mirror' if side == 'back' else ''} --layers {letter}.Cu,{letter}.Mask,{letter}.SilkS -o /tmp/{item}-{side} '/repo/{board['source']}' && "
                          + " && ".join(f"cp /tmp/{item}-{side}/*-{letter}_{name}.svg /plots/{item}--{side}.{layer}.svg"
                                        for layer, name in (("Cu", "Cu"), ("Mask", "Mask"), ("SilkS", "Silkscreen"))) + ") &")
    script.append("for job in $(jobs -p); do wait $job; done")
    subprocess.run(["docker", "run", "--rm", "--network", "none", "-v", f"{ROOT}:/repo:ro", "-v", f"{plots}:/plots", pins["KICAD_IMAGE"],
                    "bash", "-ec", "\n".join(script)], check=True, stdout=subprocess.DEVNULL)
    (out / "plan.json").write_text(json.dumps(shots))
    subprocess.run(["node", str(HERE / "render.mjs"), args.modules, str(out), str(out / "plan.json")], check=True)

    jobs = []
    for shot in shots:
        board = manifest[shot["item"]]["models"][0]
        (cx, cy), scale = board["centreMm"], HEIGHT / shot["mm"]
        for layer in ("Cu", "Mask", "SilkS"):
            path = plots / f"{shot['name']}.{layer}.svg"
            text = path.read_text()
            page = float(re.search(r'viewBox="[\d.]+ [\d.]+ ([\d.]+)', text).group(1))
            x = page - cx if shot["side"] == "back" else cx
            box = f"{x - WIDTH / scale / 2} {cy - HEIGHT / scale / 2} {WIDTH / scale} {HEIGHT / scale}"
            path.write_text(re.sub(r'width="[\d.]+mm" height="[\d.]+mm" viewBox="[^"]+"', f'width="{WIDTH}" height="{HEIGHT}" viewBox="{box}"', text, count=1))
            jobs.append(str(path))
    subprocess.run(["node", str(HERE / "rasterize.mjs"), str(WIDTH), str(HEIGHT), *jobs], check=True)

    failed, rows = False, []
    sheet = Image.new("RGB", (len(shots) * 300, 2 * 367 + 24), "white")
    draw = ImageDraw.Draw(sheet)
    for at, shot in enumerate(shots):
        board = manifest[shot["item"]]["models"][0]
        picture = Image.open(out / f"{shot['name']}.png").convert("RGB")
        pixels = np.asarray(picture).astype(float)
        cu, opening, silk = (1 - np.asarray(Image.open(f"{plots}/{shot['name']}.{layer}.svg.png").convert("L")) / 255 for layer in ("Cu", "Mask", "SilkS"))
        body = np.abs(pixels - KEY).sum(2) > 150
        solid = np.asarray(Image.fromarray(body.astype(np.uint8) * 255).filter(ImageFilter.MinFilter(5))) > 0
        # How much of each surface KiCad's plots put at each pixel: covered copper, bare base, exposed copper, ink.
        ink = 1 - silk
        plotted = np.stack([cu * (1 - opening) * ink, (1 - cu) * opening * ink, cu * opening * ink, silk], 2)

        def explained(picture: np.ndarray, surfaces: np.ndarray, where: np.ndarray) -> float:
            """Share of the picture's variation that a best colour per plotted surface accounts for."""
            values, weights = picture[where], np.hstack([surfaces[where], np.ones((where.sum(), 1))])
            left = values - weights @ np.linalg.lstsq(weights, values, rcond=None)[0]
            return 1 - (left ** 2).sum() / max(((values - values.mean(0)) ** 2).sum(), 1e-9)

        both = solid & solid[:, ::-1]
        plain = plotted[solid].max() < 0.1
        right = 0 if plain else explained(pixels, plotted, solid)
        flipped = 0 if plain else explained(pixels, plotted[:, ::-1], both)
        # Artwork that equals its own mirror image cannot tell the two apart.
        symmetric = not plain and explained(plotted, plotted[:, ::-1], both) > 0.6
        if plain:
            # The picture must be plain as well.
            fine = pixels[solid].std(0).max() < 6
        scale = HEIGHT / shot["mm"]
        ys, xs = np.nonzero(body)
        size = ((xs.max() - xs.min() + 1) / scale, (ys.max() - ys.min() + 1) / scale)
        fits = all(abs(a - b) <= 1.5 / scale for a, b in zip(size, board["dimensionsMm"]))
        good = fits and (fine if plain else right > 0.8 and (symmetric or right > flipped + 0.2))
        failed |= not good
        score = "one plain surface in both" if plain else f"match {right:.3f}, if mirrored {flipped:.3f}{' (symmetric artwork)' if symmetric else ''}"
        rows.append(f"{'ok  ' if good else 'FAIL'} {shot['name']}: {size[0]:.2f} x {size[1]:.2f} mm, {score}")
        kind = np.where(silk > .5, 4, (cu > .5) * 1 + (opening > .5) * 2)
        colors = np.array([[70, 80, 90], [120, 130, 140], [190, 170, 120], [230, 190, 60], [255, 255, 255]], np.uint8)[kind]
        colors[~body] = 255
        for row, image in enumerate((picture, Image.fromarray(colors))):
            sheet.paste(image.resize((300, 367)), (at * 300, 24 + row * 367))
        draw.text((at * 300 + 4, 6), shot["name"], fill="black")
    sheet.save(out / "comparison.png")
    print("\n".join(rows))
    sys.exit(failed)


if __name__ == "__main__":
    main()
