#!/usr/bin/env python3
"""Read native boards with KiCad itself. Runs inside the pinned KiCad container.

Writes, per board, board.json (outline, drills, thickness) and one SVG
per artwork layer. Reads the repository from /repo, which is mounted read-only.
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pcbnew

REPO = Path("/repo")
WORK = Path("/work")
LAYERS = ["F.Cu", "B.Cu", "F.Mask", "B.Mask", "F.SilkS", "B.SilkS"]
ARC_ERROR = pcbnew.FromMM(0.005)


def ring(chain):
    return [[round(pcbnew.ToMM(chain.CPoint(i).x), 5), round(pcbnew.ToMM(chain.CPoint(i).y), 5)]
            for i in range(chain.PointCount())]


def polygons(poly):
    return [{"outer": ring(poly.Outline(i)),
             "holes": [ring(poly.Hole(i, h)) for h in range(poly.HoleCount(i))]}
            for i in range(poly.OutlineCount())]


def extract(relative, target):
    source = REPO / relative
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        # KiCad may write beside a board; give it a private copy.
        copy = Path(temp) / "board.kicad_pcb"
        shutil.copyfile(source, copy)
        board = pcbnew.LoadBoard(str(copy))
        outline = pcbnew.SHAPE_POLY_SET()
        if not board.GetBoardPolygonOutlines(outline, False):
            raise SystemExit(f"{relative}: Edge.Cuts is not a closed outline")
        drills = []
        for pad in board.GetPads():
            size = pad.GetDrillSize()
            if size.x <= 0:
                continue
            hole = pcbnew.SHAPE_POLY_SET()
            pad.TransformHoleToPolygon(hole, 0, ARC_ERROR, pcbnew.ERROR_INSIDE)
            position = pad.GetPosition()
            drills.append({"at": [pcbnew.ToMM(position.x), pcbnew.ToMM(position.y)],
                           "size": [pcbnew.ToMM(size.x), pcbnew.ToMM(size.y)],
                           "angle": pad.GetOrientation().AsDegrees(),
                           "plated": pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH,
                           "polygon": polygons(hole)[0]["outer"]})
        if list(board.GetTracks()):
            raise SystemExit(f"{relative}: tracks or vias are not supported; extend the generator")
        plots = Path(temp) / "plots"
        subprocess.run(["kicad-cli", "pcb", "export", "svg", "--mode-multi", "--page-size-mode", "0",
                        "--exclude-drawing-sheet", "--black-and-white", "--drill-shape-opt", "0",
                        "--layers", ",".join(LAYERS), "--output", str(plots), str(copy)],
                       check=True, stdout=subprocess.DEVNULL)
        for layer in LAYERS:
            name = layer.replace(".", "_").replace("SilkS", "Silkscreen")
            shutil.copyfile(plots / f"board-{name}.svg", target / f"{layer}.svg")
    (target / "board.json").write_text(json.dumps({
        "source": relative,
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "kicad": pcbnew.Version(),
        "thickness": pcbnew.ToMM(board.GetDesignSettings().GetBoardThickness()),
        "polygons": polygons(outline),
        "drills": drills,
    }))
    print(relative, flush=True)


if __name__ == "__main__":
    for argument in sys.argv[1:]:
        extract(argument, WORK / argument)
