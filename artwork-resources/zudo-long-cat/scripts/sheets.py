"""Build matched comparison sheets: approved art, manufacturing adaptation, actual CAM."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from hashlib import sha256
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from adapt import BOARD_H, BOARD_W, HEIGHT, PRODUCTS, ROOT, SCALE, TOP, adapted
from fabricate import SLOTS
from svg_regions import BLACK, GOLD, WHITE

PX = 4  # rendered pixels per artwork unit; sheets are reduced from this
STAGES = ("approved", "adapted", "cam")
TITLES = {"approved": "Approved art", "adapted": "Manufacturing adaptation", "cam": "Actual CAM"}
NOTE = "CAM colours: gold = exposed copper, grey = slot, green rim = bare laminate in the mount aperture"
PAPER, INK = "#f4f1ea", "#24262b"
CROPS = {  # face, centre in approved units, width in units
    "eyes": ("front", (177, 160), 130), "paw left": ("front", (70, 190), 130), "paw right": ("front", (280, 205), 130),
    "upper mount": ("front", (118, 10), 170), "lower mount": ("front", (231, 1400), 190),
    "rear upper mount": ("back", (231, 10), 190), "rear lower mount": ("back", (118, 1400), 190),
}
DETAILS = {
    "god": {"rails and rays": ("front", (60, 330), 130), "ring crossings": ("back", (150, 230), 130)},
    "screw": {"ribbon crossing": ("front", (290, 440), 130), "rear coil": ("back", (300, 270), 130)},
    "uneri": {"dot transition": ("front", (70, 390), 130), "rear crossings": ("back", (70, 200), 130)},
    "drops": {"pendant rings": ("front", (80, 520), 120), "rear terminals": ("back", (270, 860), 130)},
    "earth": {"globe": ("front", (285, 1240), 150), "rear sun rays": ("back", (270, 720), 150)},
    "stars": {"meteor core": ("front", (90, 620), 150), "rear spark": ("back", (301, 653), 130)},
    "crystal": {"portal corner": ("front", (150, 540), 130), "rear quartz": ("back", (133, 467), 130)},
}


def save(image, path):
    """Few flat colours: a palette keeps the evidence small without visible change."""
    image.quantize(96, dither=Image.Dither.NONE).save(path, optimize=True)


def font(size):
    return ImageFont.load_default(size)


def jobs_for(product, work, views):
    name, jobs = f"zudo-long-cat-{product}", []
    w, h = 350, round(HEIGHT)
    for face in ("front", "back"):
        source = (ROOT / f"artwork/{name}/{face}.svg").read_text()
        # Some browsers draw strokes with an invalid negative width as a hairline.
        # The approved picture does not show them, so the sheets omit them (04C-01).
        source = re.sub(r'<path [^>]*stroke-width="-[\d.]+"[^>]*/>', "", source)
        approved = work / f"{product}-{face}-approved.svg"
        approved.write_text(source)
        changed = work / f"{product}-{face}-adapted.svg"
        changed.write_text(adapted(product, face)[0])
        for stage, path, height in (("approved", approved, 1360), ("adapted", changed, h),
                                    ("cam", views / f"{name}-{face}.svg", h)):
            jobs.append({"in": str(path), "out": str(work / f"{product}-{face}-{stage}.png"), "w": w, "h": height, "scale": PX})
    return jobs


def colour_mask(image, colour):
    """White where the pixel is nearest to `colour`. Antialiased pixels go to one side."""
    palette = Image.new("P", (1, 1))
    names = [BLACK, WHITE, GOLD, "#7d8590", "#6f9a72"]
    rgb = [int(c[i:i + 2], 16) for c in names for i in (1, 3, 5)]
    palette.putpalette(rgb + rgb[:3] * (256 - len(names)))
    wanted = names.index(colour)
    return image.quantize(palette=palette, dither=Image.Dither.NONE).point(lambda v: 255 if v == wanted else 0, "L")


def render_check(work, product, face, dropped):
    """Compare the browser rendering of the adapted art with CAM over the whole board.

    This does not use the generator's own SVG resolver. A difference counts when a
    square of `size` pixels fits inside it, so only width-limit corrections pass.
    """
    images = {stage: Image.open(work / f"{product}-{face}-{stage}.png").convert("RGB") for stage in ("adapted", "cam")}
    unit = PX / SCALE  # pixels per millimetre
    ignore = Image.new("L", images["cam"].size, 255)
    draw = ImageDraw.Draw(ignore)
    w, h = ignore.size
    edge = round(0.40 * unit)
    draw.rectangle((0, 0, w - 1, h - 1), outline=0, width=edge)
    for x, y in SLOTS[face]:
        half_w, half_h = 11.08 / 2 + 0.3, 4.0 / 2 + 0.3
        draw.rounded_rectangle([v * unit for v in (x - half_w, y - half_h, x + half_w, y + half_h)], half_h * unit, fill=0)
    for bounds in dropped:
        draw.rectangle([v * unit + d for v, d in zip(bounds, (-3, -3, 3, 3))], fill=0)
    result = {}
    for label, colour, size in (("gold", GOLD, 13), ("silk", WHITE, 9)):
        want, have = (colour_mask(images[s], colour) for s in ("adapted", "cam"))
        for change, delta in (("Added", ImageChops.subtract(have, want)), ("Lost", ImageChops.subtract(want, have))):
            left = ImageChops.multiply(delta, ignore).filter(ImageFilter.MinFilter(size))
            box = left.getbbox()
            result[label + change] = [round(v / unit, 2) for v in box] if box else None
    return result


def panel(work, product, face, stage):
    """Return the image on a common canvas in approved coordinates."""
    image = Image.open(work / f"{product}-{face}-{stage}.png").convert("RGB")
    canvas = Image.new("RGB", (350 * PX, round(HEIGHT) * PX), PAPER)
    canvas.paste(image, (0, round(TOP * PX) if stage == "approved" else 0))
    return canvas


def sheet(work, product, out):
    width, gap, top = 330, 26, 74
    height = round(HEIGHT * width / 350)
    image = Image.new("RGB", (6 * width + 7 * gap + 40, height + top + 30), PAPER)
    draw = ImageDraw.Draw(image)
    draw.text((gap, 10), f"zudo-long-cat-{product}", fill=INK, font=font(22))
    draw.text((image.width - gap, 14), NOTE, fill=INK, font=font(15), anchor="ra")
    x = gap
    for face in ("front", "back"):
        for stage in STAGES:
            draw.text((x, 46), f"{face}: {TITLES[stage]}", fill=INK, font=font(15))
            image.paste(panel(work, product, face, stage).resize((width, height), Image.LANCZOS), (x, top))
            x += width + gap
        x += 40
    save(image, out / f"zudo-long-cat-{product}-comparison.png")


def crops(work, product, out):
    size, gap, left = 300, 14, 14
    entries = {**CROPS, **DETAILS[product]}
    image = Image.new("RGB", (left + len(entries) * (size + gap), 3 * (size + gap) + 60), PAPER)
    draw = ImageDraw.Draw(image)
    draw.text((left, 6), f"zudo-long-cat-{product}: rows show approved art, manufacturing adaptation, actual CAM",
              fill=INK, font=font(18))
    draw.text((image.width - 14, 8), NOTE, fill=INK, font=font(15), anchor="ra")
    for i, (title, (face, (cx, cy), span)) in enumerate(entries.items()):
        x = left + i * (size + gap)
        draw.text((x, 34), title, fill=INK, font=font(15))
        for j, stage in enumerate(STAGES):
            half = span * PX / 2
            px, py = cx * PX, (cy + TOP) * PX
            source = panel(work, product, face, stage)
            crop = Image.new("RGB", (int(2 * half), int(2 * half)), PAPER)
            crop.paste(source, (int(half - px), int(half - py)))
            image.paste(crop.resize((size, size), Image.LANCZOS), (x, 58 + j * (size + gap)))
    save(image, out / f"zudo-long-cat-{product}-details.png")


def overview(work, out):
    width, gap = 230, 18
    height = round(HEIGHT * width / 350)
    image = Image.new("RGB", (7 * (width + gap) + gap, 2 * (height + 44) + 10), PAPER)
    draw = ImageDraw.Draw(image)
    for i, product in enumerate(PRODUCTS):
        for j, face in enumerate(("front", "back")):
            x, y = gap + i * (width + gap), 36 + j * (height + 44)
            draw.text((x, y - 26), f"{product} {face}", fill=INK, font=font(16))
            image.paste(panel(work, product, face, "cam").resize((width, height), Image.LANCZOS), (x, y))
    save(image, out / "zudo-long-cat-cam-overview.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generated", type=Path, default=ROOT / "generated")
    args = parser.parse_args()
    generated = args.generated.resolve()
    work, out = generated / "render", ROOT / "validation"
    work.mkdir(parents=True, exist_ok=True)
    listing = work / "jobs.json"
    listing.write_text(json.dumps([j for p in PRODUCTS for j in jobs_for(p, work, generated / "views")]))
    subprocess.run(["node", str(ROOT / "scripts/render_svg.cjs"), str(listing)], check=True)
    corrections = json.loads((ROOT / "manufacturing/adaptations.json").read_text())
    checks = {f"zudo-long-cat-{p}": {face: render_check(work, p, face, corrections[f"zudo-long-cat-{p}"][face]["cutOffSpecksDroppedAtMm"])
                                     for face in ("front", "back")} for p in PRODUCTS}
    failed = [f"{n} {face} {k} {v}" for n, faces in checks.items() for face, r in faces.items() for k, v in r.items() if v]
    (out / "render-comparison.json").write_text(json.dumps({
        "method": "Chromium rendering of the adapted SVG against CAM, whole board; null means no unexplained difference",
        "outcome": "fail" if failed else "pass",
        "boardSha256": {n: sha256((ROOT.parents[1] / f"panels/art-{n}/{n}.kicad_pcb").read_bytes()).hexdigest() for n in checks},
        "boards": checks}, indent=2) + "\n")
    print("render comparison", "fail" if failed else "pass", *failed, sep="\n  " if failed else " ")
    for product in PRODUCTS:
        sheet(work, product, out)
        crops(work, product, out)
    overview(work, out)
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
