"""Build matched comparison sheets: approved art, manufacturing adaptation, actual CAM."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from adapt import BOARD_H, BOARD_W, HEIGHT, PRODUCTS, ROOT, SCALE, TOP, adapted
from svg_regions import BLACK

PX = 4  # rendered pixels per artwork unit; sheets are reduced from this
STAGES = ("approved", "adapted", "cam")
TITLES = {"approved": "Approved art", "adapted": "Manufacturing adaptation", "cam": "Actual CAM"}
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
        # Strokes with an invalid negative width do not paint in the approved render.
        source = re.sub(r'<path [^>]*stroke-width="-[\d.]+"[^>]*/>', "", source)
        approved = work / f"{product}-{face}-approved.svg"
        approved.write_text(source)
        changed = work / f"{product}-{face}-adapted.svg"
        changed.write_text(adapted(product, face)[0])
        for stage, path, height in (("approved", approved, 1360), ("adapted", changed, h),
                                    ("cam", views / f"{name}-{face}.svg", h)):
            jobs.append({"in": str(path), "out": str(work / f"{product}-{face}-{stage}.png"), "w": w, "h": height, "scale": PX})
    return jobs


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
    for product in PRODUCTS:
        sheet(work, product, out)
        crops(work, product, out)
    overview(work, out)


if __name__ == "__main__":
    main()
