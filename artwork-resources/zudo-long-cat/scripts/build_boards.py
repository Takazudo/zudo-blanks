"""Write the seven native KiCad projects from the resolved, manufacturable regions.

Outline, slots and stack-up header are copied from the native 3U 6HP blank, so no
mechanical value is derived from artwork.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import shutil
import uuid
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import shapely
from shapely.geometry import MultiPolygon, box
from shapely.ops import unary_union

from adapt import PRODUCTS, ROOT, main as write_adapted
from fabricate import build_face, mirror
from svg_regions import polygons

REPO = ROOT.parents[1]
REFERENCE = REPO / "panels/alumi-blanks-v1-3U-6hp/6hp.kicad_pcb"
SLOT_FOOTPRINT = ROOT / "footprints/zudo-long-cat.pretty/rail-slot-10.28x3.2-tight-mask.kicad_mod"
NAMESPACE = uuid.UUID("6b0c5a5e-5d0b-5f43-9a38-0a7c9f2f6c01")
SEAM = 0.02  # overlap between split pieces, so no hairline appears between them
STACKUP = '''		(stackup
			(layer "F.SilkS" (type "Top Silk Screen") (color "White"))
			(layer "F.Mask" (type "Top Solder Mask") (color "Black") (thickness 0.01))
			(layer "F.Cu" (type "copper") (thickness 0.035))
			(layer "dielectric 1" (type "core") (thickness 1.51) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
			(layer "B.Cu" (type "copper") (thickness 0.035))
			(layer "B.Mask" (type "Bottom Solder Mask") (color "Black") (thickness 0.01))
			(copper_finish "ENIG")
			(dielectric_constraints no)
		)
'''


def without_holes(geometry):
    """Split holed polygons into simple overlapping pieces; the union is unchanged."""
    result = []

    def split(piece):
        for part in polygons(piece).geoms:
            if not part.interiors:
                result.append(part)
                continue
            x0, y0, x1, y1 = part.bounds
            holes = [h.envelope.centroid for h in part.interiors]
            axis = x1 - x0 >= y1 - y0
            middle = (x0 + x1) / 2 if axis else (y0 + y1) / 2
            cut = min((c.x if axis else c.y for c in holes), key=lambda v: abs(v - middle))
            if axis:
                halves = box(x0 - 1, y0 - 1, cut + SEAM / 2, y1 + 1), box(cut - SEAM / 2, y0 - 1, x1 + 1, y1 + 1)
            else:
                halves = box(x0 - 1, y0 - 1, x1 + 1, cut + SEAM / 2), box(x0 - 1, cut - SEAM / 2, x1 + 1, y1 + 1)
            for half in halves:
                split(part.intersection(half))
    split(geometry)
    return result


def ring_points(polygon):
    points = []
    for x, y in polygon.exterior.coords[:-1]:
        point = (round(x, 4), round(y, 4))
        if not points or point != points[-1]:
            points.append(point)
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    return points


def number(v):
    return f"{v:.4f}".rstrip("0").rstrip(".") if v else "0"


def emit(geometry, layer, seed):
    blocks, written = [], []
    for part in without_holes(geometry):
        points = ring_points(part)
        shape = shapely.Polygon(points) if len(points) > 2 else None
        if shape is None or shape.area < 1e-5:
            continue
        if not shape.is_valid:
            shape = shapely.make_valid(shape)
            for sub in polygons(shape).geoms:
                blocks.extend(emit(sub, layer, f"{seed}/r{len(blocks)}")[0])
                written.append(sub)
            continue
        written.append(shape)
        rows = [" ".join(f"(xy {number(x)} {number(y)})" for x, y in points[i:i + 6]) for i in range(0, len(points), 6)]
        body = "\n\t\t\t".join(rows)
        blocks.append(f'\t(gr_poly\n\t\t(pts\n\t\t\t{body}\n\t\t)\n\t\t(stroke\n\t\t\t(width 0)\n\t\t\t(type solid)\n\t\t)\n'
                      f'\t\t(fill yes)\n\t\t(layer "{layer}")\n'
                      f'\t\t(uuid "{uuid.uuid5(NAMESPACE, f"{seed}/{layer}/{len(blocks)}")}")\n\t)\n')
    drift = unary_union(written).symmetric_difference(geometry).area if written else geometry.area
    if drift > 0.02:
        raise ValueError(f"{seed} {layer}: serialization changed {drift:.4f} mm2")
    return blocks, drift


def slot_footprint(match):
    """The series slot at the position of the native one: same drill, tight mask opening."""
    position = re.search(r"\n\t\t(\(at [^)]*\))\n", match[0])[1]
    body = SLOT_FOOTPRINT.read_text().replace("(footprint \"", "(footprint \"zudo-long-cat:", 1)
    body = re.sub(r'\t\((version|generator|generator_version) [^\n]*\n', "", body)
    lines = body.rstrip().splitlines()
    at = lines.index('\t(layer "F.Cu")') + 1
    lines[at:at] = [f'\t(uuid "{uuid.uuid5(NAMESPACE, position)}")', f"\t{position}"]
    # Item ids must differ between the two copies.
    text = re.sub(r'\(uuid "([^"]+)"\)', lambda m: f'(uuid "{uuid.uuid5(NAMESPACE, position + m[1])}")', "\n".join(lines))
    return "\n".join("\t" + line for line in text.splitlines()) + "\n"


def reference_header(name):
    """Native board text up to the artwork, minus the User.1 drawing guides."""
    text = REFERENCE.read_text()
    guides = re.compile(r'\t\(gr_poly\n(?:(?!\n\t\)\n).)*?\(layer "User\.1"\)(?:(?!\n\t\)\n).)*\n\t\)\n', re.S)
    text, n = guides.subn("", text)
    if n != 4:
        raise ValueError(f"Expected four reference guides, found {n}")
    text, n = re.subn(r'\t\(footprint "zudo-blanks:.*?\n\t\)\n', slot_footprint, text, flags=re.S)
    if n != 2:
        raise ValueError(f"Expected two reference slots, found {n}")
    text = text.replace("\t(setup\n", "\t(setup\n" + STACKUP, 1)
    text = re.sub(r'\(uuid "([^"]+)"\)', lambda m: f'(uuid "{uuid.uuid5(NAMESPACE, name + m[1])}")', text)
    tail = "\t(embedded_fonts no)\n)"
    head, _, rest = text.rpartition(tail)
    if rest.strip():
        raise ValueError("Unexpected reference board ending")
    return head, tail + "\n"


def project(name):
    data = copy.deepcopy(json.loads(REFERENCE.with_suffix(".kicad_pro").read_text()))
    settings = data["board"]["design_settings"]
    settings["rules"].update(min_clearance=0.0, min_copper_edge_clearance=0.30, min_hole_clearance=0.30,
                             min_silk_clearance=0.15, min_track_width=0.25, solder_mask_to_copper_clearance=0.0)
    for key in settings["rule_severities"]:
        settings["rule_severities"][key] = "error"
    data["meta"]["filename"] = name + ".kicad_pro"
    return json.dumps(data, indent=2) + "\n"


def build_text(product, front, back):
    """Return the board file text, polygon counts and serialization drift."""
    name = f"zudo-long-cat-{product}"
    regions = {"F.Cu": front.copper, "F.Mask": front.mask, "F.SilkS": front.silk,
               "B.Cu": mirror(back.copper), "B.Mask": mirror(back.mask)}
    head, tail = reference_header(name)
    blocks, drift, counts = [], {}, {}
    for layer, geometry in regions.items():
        made, delta = emit(geometry, layer, name)
        blocks += made
        drift[layer], counts[layer] = round(delta, 6), len(made)
    return head + "".join(blocks) + tail, counts, drift


def build(product):
    name = f"zudo-long-cat-{product}"
    directory = REPO / f"panels/art-{name}"
    directory.mkdir(parents=True, exist_ok=True)
    front, back = build_face(product, "front"), build_face(product, "back")
    text, counts, drift = build_text(product, front, back)
    (directory / f"{name}.kicad_pcb").write_text(text)
    (directory / f"{name}.kicad_pro").write_text(project(name))
    shutil.copyfile(ROOT / "footprints/fp-lib-table", directory / "fp-lib-table")
    return name, {"front": front.log, "back": back.log, "polygons": counts, "serializationDriftMm2": drift}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("products", nargs="*", default=list(PRODUCTS))
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    unknown = set(args.products) - set(PRODUCTS)
    if unknown:
        parser.error(f"Unknown products: {sorted(unknown)}")
    write_adapted()
    path = ROOT / "manufacturing/adaptations.json"
    log = json.loads(path.read_text()) if path.exists() else {}
    with ProcessPoolExecutor(args.jobs) as pool:
        for name, entry in pool.map(build, args.products):
            log[name] = entry
            print(name, entry["polygons"], flush=True)
    path.write_text(json.dumps(dict(sorted(log.items())), indent=2) + "\n")


if __name__ == "__main__":
    main()
