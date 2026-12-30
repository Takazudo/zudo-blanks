"""Fill the order folder from verified packages. Refuses once the order is placed.

Run after verify.py and sheets.py. Hand-written files in the folder are kept.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

from adapt import BOARD_H, BOARD_W, PRODUCTS, ROOT
from sheets import INK, PAPER, font, save

REPO = ROOT.parents[1]
ORDER = REPO / "orders/2026-12-24--zudo-long-cat"
SETTINGS = {
    "baseMaterial": "FR-4", "layers": 2, "dimensionsMm": [BOARD_W, BOARD_H], "differentDesigns": 1,
    "deliveryFormat": "Single PCB", "thicknessMm": 1.6, "colour": "Black", "silkscreen": "White",
    "surfaceFinish": "ENIG", "goldThickness": "1U\"", "outerCopperWeightOz": 1, "markOnPcb": "Remove Mark",
    "confirmProductionFile": True, "assembly": False, "stencil": False,
    "remark": "Both faces are artwork. Please do not add any marks, order numbers or copper thieving, and do not change "
              "the mask openings. Front silkscreen only, no silkscreen on the back.",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def preview(render, product):
    """Front and back from CAM, for comparison with the factory viewer."""
    width, gap, top = 420, 30, 60
    height = round(width * BOARD_H / BOARD_W)
    image = Image.new("RGB", (2 * width + 3 * gap, height + top + gap), PAPER)
    draw = ImageDraw.Draw(image)
    for i, face in enumerate(("front", "back")):
        x = gap + i * (width + gap)
        draw.text((x, 20), f"{product} {face}" + (" (seen from behind)" if i else ""), fill=INK, font=font(20))
        source = Image.open(render / f"{product}-{face}-cam.png").convert("RGB")
        image.paste(source.resize((width, height), Image.LANCZOS), (x, top))
    save(image, ORDER / f"previews/zudo-long-cat-{product}.png")


def checksums(folder):
    files = sorted(p for p in folder.rglob("*") if p.is_file() and p.name != "SHA256SUMS")
    (folder / "SHA256SUMS").write_text("".join(f"{sha(p)}  {p.relative_to(folder).as_posix()}\n" for p in files))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generated", type=Path, default=ROOT / "generated")
    parser.add_argument("--quantity", type=int, default=25)
    args = parser.parse_args()
    record = ORDER / "order.json"
    if record.exists() and json.loads(record.read_text())["status"] != "prepared":
        raise SystemExit("This order is no longer in preparation. Start a new folder under orders/.")
    index = json.loads((ROOT / "validation/verification.json").read_text())
    if index["outcome"] != "pass":
        raise SystemExit("verification.json does not pass")
    lines = []
    for folder in ("gerbers", "previews"):
        (ORDER / folder).mkdir(parents=True, exist_ok=True)
    for product in PRODUCTS:
        board = index["boards"][f"zudo-long-cat-{product}"]
        package = args.generated / "packages" / board["package"]["file"]
        if sha(package) != board["package"]["sha256"]:
            raise SystemExit(f"{package.name} is not the verified file")
        shutil.copyfile(package, ORDER / "gerbers" / package.name)
        preview(args.generated / "render", product)
        lines.append({"design": f"zudo-long-cat-{product}", "quantity": args.quantity,
                      "gerbers": f"gerbers/{package.name}", "gerbersSha256": board["package"]["sha256"],
                      "preview": f"previews/zudo-long-cat-{product}.png",
                      "board": board["board"]["path"], "boardSha256": board["board"]["sha256"]})
    record.write_text(json.dumps({
        "schemaVersion": 1, "status": "prepared", "preparedOn": "2026-12-24", "supplier": "JLCPCB",
        "quantityBasis": "Proposal: the quantity of every line in the previous order. The owner confirms it before ordering.",
        "settings": SETTINGS, "lines": lines}, indent=2) + "\n")
    checksums(ORDER)


if __name__ == "__main__":
    main()
