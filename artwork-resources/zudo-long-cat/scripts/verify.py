"""Export every board with KiCad and check the actual CAM files independently.

Writes CAM, ZIPs and views to an ignored output directory and compact evidence to
validation/. Exits non-zero if any check fails.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
from importlib.metadata import version
from pathlib import Path

import shapely
from lxml import etree
from shapely.affinity import affine_transform
from shapely.geometry import MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union

from adapt import BOARD_H, BOARD_W, PRODUCTS, ROOT, SCALE, TOP
from cam import drill_records, read_drill, read_gerber, read_outline
from fabricate import POLICY, closed, drills, grow, mirror, opened, trim_gold, trim_zone
from svg_regions import BLACK, EMPTY, GOLD, WHITE, polygons, resolve_svg

REPO = ROOT.parents[1]
KICAD = str(ROOT / "scripts/kicad.sh")
RULE, TOL = POLICY["rulesMm"], POLICY["toleranceMm"]
LAYERS = {"F.Cu": "F_Cu", "B.Cu": "B_Cu", "F.Mask": "F_Mask", "B.Mask": "B_Mask", "F.SilkS": "F_Silkscreen",
          "Edge.Cuts": "Edge_Cuts"}
ABSENT = {"B.SilkS": "B_Silkscreen", "F.Paste": "F_Paste", "B.Paste": "B_Paste"}
REFERENCE_DRILL = REPO / "panels/alumi-blanks-v1-3U-6hp/gerber/6hp-NPTH.drl"
RINGS = {"drops": 18, "stars": 9}
LAMINATE = "#6f9a72"  # evidence colour for an opening without copper


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else Path(data).read_bytes()).hexdigest()


def content_sha(path):
    """Hash without the creation timestamps KiCad writes into every export."""
    lines = [l for l in Path(path).read_text().splitlines()
             if "CreationDate" not in l and "Created by KiCad" not in l and "DRILL file KiCad" not in l]
    return sha("\n".join(lines).encode())


def run(*args):
    result = subprocess.run([KICAD, *args], text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(f"{' '.join(args)}\n{result.stdout}{result.stderr}")
    return result.stdout


def export(name, out):
    board = REPO / f"panels/art-{name}/{name}.kicad_pcb"
    target = out / "cam" / name
    shutil.rmtree(target, ignore_errors=True)
    (target / "absent").mkdir(parents=True)
    run("pcb", "drc", "--format", "json", "--units", "mm", "--severity-all", "--output", f"{target}/drc.json", str(board))
    common = ["--precision", "6", "--no-protel-ext"]
    run("pcb", "export", "gerbers", "--layers", ",".join(LAYERS), *common, "--output", f"{target}/", str(board))
    run("pcb", "export", "gerbers", "--layers", ",".join(ABSENT), *common, "--output", f"{target}/absent/", str(board))
    run("pcb", "export", "drill", "--format", "excellon", "--drill-origin", "absolute", "--excellon-units", "mm",
        "--excellon-zeros-format", "decimal", "--excellon-oval-format", "route", "--excellon-separate-th",
        "--output", f"{target}/", str(board))
    return name


def residue(g, width, mode):
    """Area under a minimum width. Corner rounding of the test disk is discounted."""
    size = width - TOL
    delta = opened(g, size) if mode == "width" else closed(g, size)
    diff = polygons(g.difference(delta) if mode == "width" else delta.difference(g))
    # A true violation is a strip or neck; rounded corners leave crescents thinner than the tolerance.
    return round(sum(p.area for p in diff.geoms if p.area > 0.0005 and not p.buffer(-TOL).is_empty), 4)


def gap(a, b):
    return round(a.distance(b), 4) if not a.is_empty and not b.is_empty else None


def ring_centres(product, face):
    root = etree.parse(str(ROOT / f"artwork/zudo-long-cat-{product}/{face}.svg")).getroot()
    rings = []
    for group in root.iter("{*}g"):
        if str(group.get("id", "")).startswith("surface-ring-"):
            circles = [c for c in group if etree.QName(c).localname == "circle"]
            inner, outer = circles[-1], circles[-2]
            if inner.get("fill") != BLACK or outer.get("fill") != GOLD:
                raise ValueError("Unexpected ring structure")
            rings.append(tuple(float(inner.get(k)) for k in ("cx", "cy", "r")) + (float(outer.get("r")),))
    return rings


def check_rings(product, face, mask, copper, holes):
    bad = []
    rings = ring_centres(product, face)
    for cx, cy, r_in, r_out in rings:
        centre = Point(cx * SCALE, (cy + TOP) * SCALE)
        black = centre.buffer((r_in * SCALE) - 0.03)
        gold = centre.buffer(r_out * SCALE - 0.03, quad_segs=32).difference(centre.buffer(r_in * SCALE + 0.03, quad_segs=32))
        if mask.intersects(black) or not mask.buffer(1e-4).covers(gold) or not copper.buffer(1e-4).covers(gold) \
                or holes.distance(centre) <= r_out * SCALE:
            bad.append([cx, cy])
    return {"expected": RINGS[product], "found": len(rings), "failed": bad}


def similarity(a, b):
    return a.intersection(b).area / a.union(b).area


def approved_regions(product, face):
    text = (ROOT / f"artwork/zudo-long-cat-{product}/{face}.svg").read_text()
    text = re.sub(r'<path [^>]*stroke-width="-[\d.]+"[^>]*/>', "", text)
    text = re.sub(r'<circle cx="(30|320)" cy="(26|1334)" r="22"[^>]*/>', "", text)
    white, gold, _ = resolve_svg(text)
    to_mm = lambda g: polygons(affine_transform(g, [SCALE, 0, 0, SCALE, 0, TOP * SCALE]))
    return to_mm(white), to_mm(gold)


def split_mounts(mask, face_or_board):
    """Separate the two slot openings from decorative openings."""
    zone = grow(drills(face_or_board), 0.05)
    mounts = [p for p in mask.geoms if zone.covers(p)]
    decor = [p for p in mask.geoms if not zone.covers(p)]
    return MultiPolygon(mounts), MultiPolygon(decor)


def check(args):
    name, out = args
    product = name.rsplit("-", 1)[1]
    cam = Path(out) / "cam" / name
    problems = []

    def need(ok, message):
        if not ok:
            problems.append(message)

    drc = json.loads((cam / "drc.json").read_text())
    ignored = sorted(c["key"] for c in drc.get("ignored_checks", []))
    kinds = [v["type"] for v in drc["violations"]] + [v["type"] for v in drc["unconnected_items"]]
    need(not kinds, f"DRC: {kinds}")
    need(not ignored, f"DRC ignored checks: {ignored}")
    text = (REPO / f"panels/art-{name}/{name}.kicad_pcb").read_text()
    for token in ("(via", "(segment", "(arc", "(zone", "(gr_text", "(net "):
        need(token not in text, f"Unexpected board item {token}")
    need(text.count("(pad ") == 2 and text.count("np_thru_hole") == 2, "Pad inventory")

    outline = read_outline(cam / f"{name}-Edge_Cuts.gbr")
    rectangle = outline.is_ring and Polygon(outline).equals(box(0, 0, BOARD_W, BOARD_H))
    need(rectangle, "Outline is not one closed 30 x 128.5 rectangle")
    slots, hits = read_drill(cam / f"{name}-NPTH.drl")
    pth_slots, pth_hits = read_drill(cam / f"{name}-PTH.drl")
    need(not hits and not pth_slots and not pth_hits, "Unexpected round or plated drill hits")
    need(slots == [(3.2, (6.62, 3.0), (13.7, 3.0)), (3.2, (16.3, 125.5), (23.38, 125.5))], f"Slots {slots}")
    same = drill_records(cam / f"{name}-NPTH.drl") == drill_records(REFERENCE_DRILL)
    need(same, "Excellon records differ from the committed 6HP reference")

    geometry = {}
    for layer, suffix in LAYERS.items():
        if layer != "Edge.Cuts":
            geometry[layer], _ = read_gerber(cam / f"{name}-{suffix}.gbr")
    for layer, suffix in ABSENT.items():
        empty, count = read_gerber(cam / "absent" / f"{name}-{suffix}.gbr")
        need(empty.is_empty and not count, f"{layer} is not empty")

    holes = drills("front")
    measured = {}
    for side in "FB":
        copper = geometry[f"{side}.Cu"]
        mounts, decor = split_mounts(geometry[f"{side}.Mask"], "front")
        need(len(mounts.geoms) == 2 and mounts.symmetric_difference(holes).area < 0.02, f"{side} slot openings")
        edge = box(0, 0, BOARD_W, BOARD_H).exterior
        m = {
            "copperToEdge": gap(copper, edge), "copperToDrill": gap(copper, holes),
            "maskToEdge": gap(decor, edge), "maskToDrill": gap(decor, holes),
            "goldWithoutCopperMarginMm2": round(decor.difference(grow(copper, -(RULE["copperUnderMaskMargin"] - TOL))).area, 5),
            "copperBelowMinimumWidthMm2": residue(copper, RULE["minimumCopperWidth"], "width"),
            "copperGapBelowMinimumMm2": residue(copper, RULE["minimumSeparateCopperGap"], "gap"),
            "goldBelowMinimumWidthMm2": residue(decor, RULE["minimumVisibleGoldWidth"], "width"),
            "maskWebBelowMinimumMm2": residue(decor, RULE["minimumMaskWeb"], "gap"),
            "exposedGoldMm2": round(decor.area, 2), "copperMm2": round(copper.area, 2),
            "copperCoveragePercent": round(100 * copper.area / (BOARD_W * BOARD_H), 1),
        }
        measured[side] = m
        for key, rule in (("copperToEdge", "copperToEdgeOrDrill"), ("copperToDrill", "copperToEdgeOrDrill"),
                          ("maskToEdge", "decorativeMaskToEdgeOrDrill"), ("maskToDrill", "decorativeMaskToSlotOpening")):
            need(m[key] >= RULE[rule] - TOL, f"{side} {key} {m[key]}")
        for key in [k for k in m if "Below" in k or "Without" in k]:
            need(m[key] <= 0.001, f"{side} {key} {m[key]}")
    silk = geometry["F.SilkS"]
    openings = geometry["F.Mask"]
    measured["silk"] = s = {
        "silkToMaskOpening": gap(silk, openings), "silkToEdge": gap(silk, box(0, 0, BOARD_W, BOARD_H).exterior),
        "silkToDrill": gap(silk, holes), "silkBelowMinimumWidthMm2": residue(silk, RULE["minimumSilkWidth"], "width"),
        "silkGapBelowMinimumMm2": residue(silk, RULE["minimumSilkGap"], "gap"), "areaMm2": round(silk.area, 2)}
    need(s["silkToMaskOpening"] >= RULE["silkToMaskOpening"] - TOL, f"silkToMaskOpening {s['silkToMaskOpening']}")
    need(s["silkToEdge"] >= RULE["silkToEdge"] - TOL, f"silkToEdge {s['silkToEdge']}")
    need(s["silkBelowMinimumWidthMm2"] <= 0.001 and s["silkGapBelowMinimumMm2"] <= 0.001, "silk width or gap")

    # Compare CAM with the untouched approved art inside the band both share.
    band = box(0, TOP * SCALE + 0.7, BOARD_W, (TOP + 1290) * SCALE)
    seen = {"front": split_mounts(geometry["F.Mask"], "front")[1],
            "back": mirror(split_mounts(geometry["B.Mask"], "front")[1])}
    trim_record = {}
    for face in ("front", "back"):
        want, zone = trim_gold(face), grow(trim_zone(face), -0.02)
        have = seen[face].intersection(zone)
        # The only extra gold allowed is the filled wedge where outline and border meet.
        extra = grow(polygons(have.difference(grow(want, 0.003))), -0.13).area
        missing = want.difference(grow(have, 0.003)).area
        trim_record[face] = {"goldMm2": round(have.area, 2), "missingMm2": round(missing, 4), "extraMm2": round(extra, 4)}
        # Border ends lose about 0.025 mm2 in all, because their corners are rounded to the minimum width.
        need(missing < 0.03 and extra < 0.01, f"{face} slot outlines and borders {trim_record[face]}")
    seen = {face: polygons(g.difference(trim_zone(face))) for face, g in seen.items()}
    copper_seen = {"front": geometry["F.Cu"], "back": mirror(geometry["B.Cu"])}
    orientation, rings = {}, {}
    for face in ("front", "back"):
        white, gold = approved_regions(product, face)
        want, have = gold.intersection(band), seen[face].intersection(band)
        o = {"goldOverlap": round(similarity(want, have), 4),
             "goldOverlapIfMirrored": round(similarity(want, mirror(have)), 4)}
        extra = grow(polygons(have.difference(want)), -0.13)
        lost = grow(polygons(want.difference(have).intersection(box(0.36, 0, BOARD_W - 0.36, BOARD_H)).difference(grow(trim_zone(face), 0.02))), -0.13)
        o["goldAddedBeyondCorrectionsMm2"] = round(extra.area, 4)
        o["goldLostBeyondCorrectionsMm2"] = round(lost.area, 4)
        if face == "front":
            seen_silk = silk.intersection(band)
            changed = {"silkAddedBeyondCorrectionsMm2": seen_silk.difference(white),
                       "silkLostBeyondCorrectionsMm2": white.intersection(band).difference(silk).intersection(
                           box(0.36, 0, BOARD_W - 0.36, BOARD_H)).difference(grow(trim_zone(face), 0.02))}
            for key, delta in changed.items():
                # Anything wider than the 0.15 mm silkscreen limit counts.
                o[key] = round(grow(polygons(delta), -0.08).area, 4)
                need(o[key] < 0.02, f"{key} {o[key]}")
            o["silkOverlap"] = round(similarity(white.intersection(band), silk.intersection(band)), 4)
            need(o["silkOverlap"] > 0.97, f"silk overlap {o['silkOverlap']}")
        need(o["goldOverlap"] > 0.85 and o["goldOverlap"] > o["goldOverlapIfMirrored"] + 0.2, f"{face} orientation {o}")
        need(o["goldAddedBeyondCorrectionsMm2"] < 0.02 and o["goldLostBeyondCorrectionsMm2"] < 0.02, f"{face} artwork change {o}")
        orientation[face] = o
        if product in RINGS:
            rings[face] = check_rings(product, face, seen[face], copper_seen[face], drills(face))
            need(rings[face]["found"] == RINGS[product] and not rings[face]["failed"], f"{face} rings {rings[face]}")

    files = [cam / f"{name}-{s}.gbr" for s in LAYERS.values()] + [cam / f"{name}-NPTH.drl", cam / f"{name}-PTH.drl",
                                                                 cam / f"{name}-job.gbrjob"]
    archive = Path(out) / "packages" / f"{name}-gerbers.zip"
    archive.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(files):
            info = zipfile.ZipInfo(f.name, (2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, f.read_bytes(), compresslevel=9)
    with zipfile.ZipFile(archive) as z:
        need(z.testzip() is None and len(z.namelist()) == 9, "Archive integrity")
        for f in files:
            need(sha(z.read(f.name)) == sha(f), f"Archive bytes {f.name}")
    views(name, geometry, Path(out) / "views")
    return name, {
        "outcome": "fail" if problems else "pass", "problems": problems,
        "board": {"path": f"panels/art-{name}/{name}.kicad_pcb", "sha256": sha(text.encode())},
        "drc": {"kicad": drc["kicad_version"], "violations": len(drc["violations"]),
                "unconnected": len(drc["unconnected_items"]), "ignoredChecks": ignored},
        "outline": {"closedRectangle": bool(rectangle), "widthMm": BOARD_W, "heightMm": BOARD_H},
        "drill": {"npthSlots": [{"toolMm": t, "startMm": a, "endMm": b, "overallMm": round(b[0] - a[0] + t, 3)} for t, a, b in slots],
                  "npthRoundHits": len(hits), "pthHits": len(pth_slots) + len(pth_hits), "matchesReferenceRecords": same},
        "measuredMm": measured, "approvedArtworkComparison": orientation, "decorativeRings": rings, "slotOutlinesAndBorders": trim_record,
        "package": {"file": archive.name, "bytes": archive.stat().st_size, "sha256": sha(archive),
                    "files": {f.name: {"sha256": sha(f), "contentSha256": content_sha(f)} for f in sorted(files)}},
    }


def path_data(g):
    return "".join("M" + "L".join(f"{x:.4f} {y:.4f}" for x, y in r.coords[:-1]) + "Z"
                   for p in polygons(g).geoms for r in (p.exterior, *p.interiors))


def views(name, geometry, target):
    """Colour each face from CAM only. Openings without copper would show laminate."""
    target.mkdir(exist_ok=True)
    for side, face in (("F", "front"), ("B", "back")):
        mask, copper = geometry[f"{side}.Mask"], geometry[f"{side}.Cu"]
        flip = "" if side == "F" else f' transform="translate({BOARD_W} 0) scale(-1 1)"'
        layers = [(LAMINATE, mask), (GOLD, mask.intersection(copper))]
        if side == "F":
            layers.append((WHITE, geometry["F.SilkS"]))
        layers.append(("#7d8590", drills("front")))
        body = "".join(f'<path fill="{c}" fill-rule="evenodd" d="{path_data(g)}"/>' for c, g in layers if not g.is_empty)
        (target / f"{name}-{face}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{BOARD_W}mm" height="{BOARD_H}mm" '
            f'viewBox="0 0 {BOARD_W} {BOARD_H}"><rect width="{BOARD_W}" height="{BOARD_H}" fill="{BLACK}"/><g{flip}>{body}</g></svg>\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("products", nargs="*", default=list(PRODUCTS))
    parser.add_argument("--output", type=Path, default=ROOT / "generated")
    parser.add_argument("--skip-export", action="store_true", help="Recheck existing CAM")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    names = [f"zudo-long-cat-{p}" for p in args.products]
    if not args.skip_export:
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda n: export(n, out), names))
    with ProcessPoolExecutor(4) as pool:
        boards = dict(pool.map(check, [(n, str(out)) for n in names]))
    for name, record in boards.items():
        print(name, record["outcome"], *record["problems"], sep="\n  " if record["problems"] else " ")
    if len(names) == len(PRODUCTS):
        index = {
            "schemaVersion": 1, "outcome": "pass" if all(b["outcome"] == "pass" for b in boards.values()) else "fail",
            "scope": "Local DRC and CAM checks. No supplier acceptance, sample inspection or physical fit is implied.",
            "tools": {"kicad": run("version").strip(), "python": sys.version.split()[0],
                      **{p: version(p) for p in ("shapely", "gerbonara", "lxml")}},
            "policySha256": sha(ROOT / "manufacturing/policy.json"), "boards": boards}
        text = json.dumps(index, indent=2) + "\n"
        (ROOT / "validation").mkdir(exist_ok=True)
        (ROOT / "validation/verification.json").write_text(text)
        (out / "packages/index.json").write_text(text)
        (out / "packages/SHA256SUMS").write_text("".join(
            f'{b["package"]["sha256"]}  {b["package"]["file"]}\n' for b in boards.values()))
    raise SystemExit(any(b["outcome"] != "pass" for b in boards.values()))


if __name__ == "__main__":
    main()
