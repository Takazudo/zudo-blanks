"""Turn resolved artwork into manufacturable layer regions, in millimetres.

Coordinates are those of the viewed face, origin top left. Nothing is globally
simplified: only features under a policy limit move, and each one is logged.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

import shapely
from shapely.affinity import affine_transform
from shapely.geometry import LineString, MultiPolygon, box
from shapely.ops import unary_union

from adapt import BOARD_H, BOARD_W, ROOT, SCALE, SLOT_SIZE, SLOTS, TOP, TRIM, adapted
from svg_regions import EMPTY, polygons, resolve_svg

POLICY = json.loads((ROOT / "manufacturing/policy.json").read_text())
RULE, GEN = POLICY["rulesMm"], POLICY["generationMm"]
SEGS = 24


def slot(center, length, height):
    half = (length - height) / 2
    return LineString([(center[0] - half, center[1]), (center[0] + half, center[1])]).buffer(height / 2, quad_segs=48)


def drills(face):
    return unary_union([slot(c, *SLOT_SIZE) for c in SLOTS[face]])


def trim_gold(face):
    """The intended slot outlines and edge borders in the viewed face."""
    ring = grow(drills(face), TRIM["slotGap"] + TRIM["slotRing"]).difference(grow(drills(face), TRIM["slotGap"]))
    inset, width = TRIM["borderInset"], TRIM["borderWidth"]
    return polygons(unary_union([ring] + [box(inset, y, BOARD_W - inset, y + width)
                                          for y in (inset, BOARD_H - inset - width)]))


def trim_zone(face):
    """Everything the trim replaces: its gold plus the black gap next to the artwork."""
    band = TRIM["borderInset"] + TRIM["borderWidth"] + TRIM["artGap"]
    return polygons(unary_union([grow(drills(face), TRIM["slotGap"] + TRIM["slotRing"] + TRIM["artGap"]),
                                 box(0, 0, BOARD_W, band), box(0, BOARD_H - band, BOARD_W, BOARD_H)]))


def grow(g, d):
    return polygons(g.buffer(d, quad_segs=SEGS)) if not g.is_empty else EMPTY


def opened(g, width):
    return polygons(grow(g, -width / 2).buffer(width / 2, quad_segs=SEGS))


def closed(g, width):
    return polygons(grow(g, width / 2).buffer(-width / 2, quad_segs=SEGS))


def frame(inset):
    return box(inset, inset, BOARD_W - inset, BOARD_H - inset)


def parts_log(before, after, minimum_area):
    """Pieces that differ, largest first, with position and size."""
    delta = polygons(before.difference(after))
    items = [{"areaMm2": round(p.area, 4), "boundsMm": [round(v, 2) for v in p.bounds]}
             for p in delta.geoms if p.area >= minimum_area]
    return {"count": len(items), "totalAreaMm2": round(sum(p.area for p in delta.geoms), 4),
            "largest": sorted(items, key=lambda i: -i["areaMm2"])[:8]}


def spine(pit):
    """A thin core along the middle of a narrow piece."""
    low, high = 0.0, 0.2
    for _ in range(12):
        middle = (low + high) / 2
        low, high = (low, middle) if pit.buffer(-middle).is_empty else (middle, high)
    core = pit.buffer(-0.8 * low)
    return core if not core.is_empty else pit.representative_point()


def pieces(g):
    return [p for p in polygons(g).geoms if p.area > 1e-4 and not p.buffer(-0.001).is_empty]


def neighbours(tree, region, pit):
    near = tree.query(pit.buffer(0.003), predicate="intersects")
    return len(near)


def separate(region, width, gap):
    """Trim one of each pair of separate shapes that sit closer than `gap`.

    The larger shape gives way unless that would break it; then the smaller one
    does. Returns the region and the numbers of pairs separated and left.
    """
    shapes = [p for p in region.geoms if p.area > 1e-4]
    tree = shapely.STRtree(shapes)
    done = left = 0
    first, second = tree.query(shapes, predicate="dwithin", distance=gap - 0.001)
    for i, j in sorted((i, j) for i, j in zip(first.tolist(), second.tolist()) if i < j):
        for big, small in sorted([(i, j), (j, i)], key=lambda pair: -shapes[pair[0]].area):
            near = shapes[small].buffer(gap + 0.003, quad_segs=SEGS)
            trimmed = opened(polygons(shapes[big].difference(near)), width)
            if len(trimmed.geoms) == len(polygons(shapes[big]).geoms) and trimmed.area > 0.8 * shapes[big].area:
                shapes[big] = trimmed
                done += 1
                break
        else:
            left += 1
    return polygons(unary_union(shapes)), done, left


def settle(region, allowed, width, gap, join_separate=False):
    """Remove slivers under `width` and gaps under `gap`; return both stages and notes.

    A narrow gap inside one shape is filled. A narrow gap between two separate
    shapes is widened to the limit instead, so separate artwork is never merged.
    With `join_separate` (copper hidden under mask) every narrow gap is filled.
    """
    notes = {"pairsSeparated": 0, "pairsTooTightToSeparate": 0, "gapsWidenedBetweenSeparateShapes": 0, "pitsFilled": 0, "pitsOpened": 0}
    half = width / 2 + 0.003
    slivers = opened(polygons(region.intersection(allowed)), width)
    region = slivers
    if not join_separate:
        region, notes["pairsSeparated"], notes["pairsTooTightToSeparate"] = separate(region, width, gap)
        for _ in range(4):
            tree = shapely.STRtree(list(region.geoms))
            apart = [p for p in pieces(closed(region, gap).difference(region)) if neighbours(tree, region, p) > 1]
            if not apart:
                break
            notes["gapsWidenedBetweenSeparateShapes"] += len(apart)
            region = opened(polygons(region.difference(unary_union([spine(p).buffer(gap / 2 + 0.003) for p in apart]))), width)
    region = opened(polygons(closed(region, gap).intersection(allowed)), width)
    region = polygons(shapely.simplify(region, 0.0005))
    for attempt in range(12):
        pits = pieces(closed(region, gap - 0.004).difference(region))
        necks = pieces(region.difference(opened(region, width - 0.004)))
        if not pits and not necks:
            return slivers, region, notes
        tree = shapely.STRtree(list(region.geoms))
        fill, cut = [], []
        for pit in pits:
            apart = not join_separate and neighbours(tree, region, pit) > 1
            (cut if apart or (attempt >= 4 and not join_separate) else fill).append(
                spine(pit).buffer(half * (1 + attempt / 4)))
        notes["pitsFilled"] += len(fill)
        notes["pitsOpened"] += len(cut)
        region = region.union(unary_union(fill)).intersection(allowed).difference(unary_union(cut))
        if not cut:
            region = closed(polygons(region), gap).intersection(allowed)
        region = polygons(shapely.simplify(opened(polygons(region), width), 0.0005))
    raise ValueError(f"Width and gap limits did not settle: {[p.bounds for p in pits + necks][:3]}")


def drop_crumbs(region, art, zone):
    """Drop specks that a slot outline, border or edge cut off a larger shape. Whole small art stays."""
    tree = shapely.STRtree(list(art.geoms))
    kept, dropped = [], []
    for part in region.geoms:
        parent = max((art.geoms[i].area for i in tree.query(part, predicate="intersects")), default=0)
        limit = 0.35 if part.intersects(zone) else 0.2
        (dropped if part.area < limit and part.area < 0.5 * parent else kept).append(part)
    return MultiPolygon(kept), [[round(v, 2) for v in p.bounds] for p in dropped]


def tidy(g):
    """Bounded vertex reduction and serialization to a 0.1 um grid."""
    g = polygons(shapely.simplify(g, GEN["simplify"], preserve_topology=True))
    g = polygons(shapely.set_precision(g, GEN["grid"]))
    return shapely.normalize(g)


@dataclass
class Face:
    gold_art: object
    white_art: object
    mask: object
    copper: object
    silk: object
    log: dict


def build_face(name, face):
    svg, layout = adapted(name, face)
    width = GEN["featureWidth"]
    white, gold, resolver = resolve_svg(svg, GEN["raisedStrokeWidth"] / SCALE)
    to_mm = lambda g: polygons(affine_transform(g, [SCALE, 0, 0, SCALE, 0, TOP * SCALE]))
    white, gold = to_mm(white), to_mm(gold)
    uncut = to_mm(resolve_svg(adapted(name, face, with_trim=False)[0], GEN["raisedStrokeWidth"] / SCALE)[1])
    extra = GEN["clearanceExtra"]
    holes = drills(face)
    allowed = polygons(frame(RULE["decorativeMaskToEdgeOrDrill"] + extra).difference(
        grow(holes, RULE["decorativeMaskToEdgeOrDrill"] + extra)))
    # Outlines and borders are settled on their own, so corrections to nearby
    # artwork can never dent them.
    zone = trim_zone(face)
    edging_kept, edging, _ = settle(trim_gold(face), allowed, width, width)
    visible, art, gold_notes = settle(gold, polygons(allowed.difference(zone)), width, width)
    art, crumbs = drop_crumbs(art, uncut, grow(zone, 0.1))
    visible, mask = polygons(visible.union(edging_kept)), polygons(art.union(edging))
    mask = tidy(mask)

    margin = GEN["copperMargin"]
    copper_room = polygons(frame(RULE["copperToEdgeOrDrill"]).difference(
        grow(drills(face), RULE["copperToEdgeOrDrill"] + extra)))
    # Copper follows the exposed gold plus its margin. Gaps too narrow to etch
    # are joined beneath solder mask, so they never become exposed.
    tight = grow(mask, margin)
    copper = tidy(settle(tight, copper_room, width, width, join_separate=True)[1])

    if face == "front":
        silk_room = polygons(frame(RULE["silkToEdge"] + extra).difference(
            grow(holes, RULE["silkToEdge"] + extra)).difference(grow(mask, RULE["silkToMaskOpening"] + extra)))
        silk_kept, silk, silk_notes = settle(white, silk_room, GEN["silkWidth"], GEN["silkWidth"])
        silk = tidy(silk)
        silk_log = {**silk_notes, "removedBelowMinimumWidth": parts_log(polygons(white.intersection(silk_room)), silk_kept, 0.002),
                    "closedGapsBelowMinimum": parts_log(silk, silk_kept, 0.0005)}
    else:
        if not white.is_empty:
            raise ValueError(f"{name} rear artwork contains white")
        silk, silk_log = EMPTY, None
    raised = {}
    for event in resolver.floor.events:
        key = f'{event["fromUnits"] * SCALE:.3f}'
        raised[key] = raised.get(key, 0) + 1
    clipped = polygons(gold.intersection(allowed))
    log = {
        "layout": layout,
        "goldStrokesRaisedToMinimum": {"toMm": GEN["raisedStrokeWidth"], "countByOriginalWidthMm": dict(sorted(raised.items()))},
        "taperedRaysGivenConstantCore": len(resolver.rays),
        "goldTrimmedAtEdgesAndSlots": parts_log(polygons(uncut.difference(trim_gold(face))), polygons(clipped.difference(trim_gold(face))), 0.01),
        "goldRemovedBelowMinimumWidth": parts_log(clipped, visible, 0.002),
        "blackGapsClosedBelowMinimumWeb": parts_log(mask, visible, 0.002),
        **gold_notes,
        "cutOffSpecksDroppedAtMm": crumbs,
        "goldRemovedAroundPits": parts_log(visible, mask, 0.002),
        "hiddenCopperJoinAreaMm2": round(copper.difference(tight).area, 3),
        "silkscreen": silk_log,
        "exposedGoldAreaMm2": round(mask.area, 2), "copperAreaMm2": round(copper.area, 2),
        "silkAreaMm2": round(silk.area, 2),
    }
    return Face(gold, white, mask, copper, silk, log)


def mirror(g):
    """The single left-right reflection from the rear view to board coordinates."""
    return shapely.normalize(polygons(affine_transform(g, [-1, 0, 0, 1, BOARD_W, 0])))
