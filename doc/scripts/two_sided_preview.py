"""Render the front and back of one native board from its real KiCad layers.

Works on Linux and macOS. It needs a KiCad 10 CLI, Pillow, and Node with the
dependencies of artwork-resources/pcb-art/preview-source (see rasterize-svg.mjs).
Colours are a visual aid for black mask, ENIG and white silkscreen, not CAM proof.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

LAYERS = "F.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS"
PAPER, LAMINATE, MASK, GOLD, SILK = "#f4f3ef", "#c9c3a8", "#131415", "#dba441", "#fffef8"
PX_PER_MM, MARGIN = 16, 20
# Abutting polygons show hairline seams when antialiased, so draw hard edges large and reduce.
OVERSAMPLE = 3


def plot(path: Path) -> tuple[float, float, str]:
    """Return width, height and drawing content of a black-and-white KiCad plot."""
    text = path.read_text()
    width, height = map(float, re.search(r'viewBox="0\.0+ 0\.0+ ([\d.]+) ([\d.]+)"', text).groups())
    return width, height, text[text.index("<g "):text.rindex("</svg>")]


def paint(content: str, artwork: str, drill: str) -> str:
    """Recolour a plot. KiCad draws artwork in black and actual drill shapes in white."""
    return re.sub(r"#(000000|FFFFFF)", lambda m: artwork if m[1] == "000000" else drill, content)


def face_svg(layers: Path, stem: str, side: str) -> tuple[str, int, int]:
    width, height, copper = plot(layers / f"{stem}-{side}_Cu.svg")
    mask = plot(layers / f"{stem}-{side}_Mask.svg")[2]
    silk = plot(layers / f"{stem}-{side}_Silkscreen.svg")[2]
    full = f'<rect width="{width}" height="{height}" fill="%s"%s/>'
    # KiCad plots every layer as seen from the front, so the rear view is one left-right reflection.
    view = f'transform="translate({width} 0) scale(-1 1)"' if side == "B" else ""
    margin = MARGIN / PX_PER_MM
    pixels = round(width * PX_PER_MM) + 2 * MARGIN, round(height * PX_PER_MM) + 2 * MARGIN
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" shape-rendering="crispEdges" width="{pixels[0]}" height="{pixels[1]}" '
           f'viewBox="{-margin} {-margin} {pixels[0] / PX_PER_MM} {pixels[1] / PX_PER_MM}">'
           f'<defs><mask id="covered" maskUnits="userSpaceOnUse" x="0" y="0" width="{width}" height="{height}">'
           f'{full % ("#fff", "")}{paint(mask, "#000", "none")}</mask>'
           f'<clipPath id="board"><rect width="{width}" height="{height}"/></clipPath></defs>'
           f'<rect x="{-margin}" y="{-margin}" width="100%" height="100%" fill="{PAPER}"/>'
           f'<g {view}><g clip-path="url(#board)">{full % (LAMINATE, "")}{paint(copper, GOLD, "none")}'
           f'{full % (MASK, " mask=" + chr(34) + "url(#covered)" + chr(34))}'
           f'{paint(silk, SILK, "none")}{paint(mask, "none", PAPER)}</g></g></svg>')
    return svg, *pixels


def render_faces(board: Path, kicad: str, front: Path, back: Path) -> None:
    from PIL import Image
    from PIL.PngImagePlugin import PngInfo
    digest = hashlib.sha256(board.read_bytes()).hexdigest()
    # /tmp is shared with the pinned KiCad container on both Linux and macOS.
    with tempfile.TemporaryDirectory(prefix="panel-preview-", dir="/tmp") as temp:
        work = Path(temp)
        subprocess.run([kicad, "pcb", "export", "svg", "--mode-multi", "--page-size-mode", "2",
                        "--exclude-drawing-sheet", "--black-and-white", "--drill-shape-opt", "2",
                        "--layers", LAYERS, "--output", str(work), str(board)], check=True, stdout=subprocess.DEVNULL)
        jobs = []
        for side in "FB":
            svg, width, height = face_svg(work, board.stem, side)
            (work / f"{side}.svg").write_text(svg)
            jobs.append({"in": str(work / f"{side}.svg"), "out": str(work / f"{side}.png"), "width": width, "height": height, "scale": OVERSAMPLE})
        (work / "jobs.json").write_text(json.dumps(jobs))
        subprocess.run(["node", str(Path(__file__).with_name("rasterize-svg.mjs")), str(work / "jobs.json")], check=True)
        for side, face, target in (("F", "front", front), ("B", "back", back)):
            image = Image.open(work / f"{side}.png").convert("RGB").reduce(OVERSAMPLE)
            # A small palette keeps the flat colours and smooth edges at a fraction of the size.
            image = image.quantize(64, dither=Image.Dither.NONE)
            info = PngInfo()
            info.add_text("Source", f"{face} {digest}")
            image.save(target, optimize=True, pnginfo=info)
