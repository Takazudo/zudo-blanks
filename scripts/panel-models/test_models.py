#!/usr/bin/env python3
"""Compare the published models with the native boards, without KiCad.

The native side is read here by a separate, small parser, so a mistake in the
generator cannot hide in both.
"""
from __future__ import annotations

import copy
import json
import math
import re
import unittest

from check import problems
from glb import Model
from inventory import MANIFEST, OUTPUT, ROOT, balanced, items

MANIFEST_DATA = json.loads(MANIFEST.read_text())
BOARDS = [(e, m) for e in MANIFEST_DATA["items"] if e["kind"] != "printable" for m in e["models"]]
MODELS = {m["model"]: Model((OUTPUT / m["model"]).read_bytes()) for _, m in BOARDS}
EDGE = re.compile(r'\(layer "?Edge\.Cuts"?\)')


def numbers(text: str, key: str) -> list[float] | None:
    match = re.search(rf"\({key} ([-\d. e]+)\)", text)
    return [float(v) for v in match.group(1).split()] if match else None


def arc_points(item: str) -> tuple[list[tuple], list[tuple]]:
    """End points, and points that bound the arc."""
    start, end, mid = numbers(item, "start"), numbers(item, "end"), numbers(item, "mid")
    if mid is None:  # KiCad 5: centre, first point, sweep.
        (cx, cy), first, sweep = start, end, math.radians(numbers(item, "angle")[0])
        a0 = math.atan2(first[1] - cy, first[0] - cx)
        radius = math.dist((cx, cy), first)
    else:
        (ax, ay), (bx, by), (dx, dy) = start, mid, end
        d = 2 * (ax * (by - dy) + bx * (dy - ay) + dx * (ay - by))
        a2, b2, d2 = ax * ax + ay * ay, bx * bx + by * by, dx * dx + dy * dy
        cx, cy = (a2 * (by - dy) + b2 * (dy - ay) + d2 * (ay - by)) / d, (a2 * (dx - bx) + b2 * (ax - dx) + d2 * (bx - ax)) / d
        radius, a0 = math.dist((cx, cy), start), math.atan2(ay - cy, ax - cx)
        to_mid, to_end = ((math.atan2(q[1] - cy, q[0] - cx) - a0) % math.tau for q in (mid, end))
        sweep = to_end if to_mid <= to_end else to_end - math.tau
    points = [(cx + radius * math.cos(a0 + sweep * k / 360), cy + radius * math.sin(a0 + sweep * k / 360)) for k in range(361)]
    return [points[0], points[-1]], points


def native(path: str) -> dict:
    text = (ROOT / path).read_text()
    points, ends, closed, seen = [], [], 0, 0
    for match in re.finditer(r"\(gr_(line|arc|rect|circle|poly|curve)\b", text):
        kind = match.group(1)
        head = text[match.start():match.start() + 1000]
        if kind != "poly" and not EDGE.search(head):
            continue
        item = balanced(text, match.start())
        if not EDGE.search(item):
            continue
        seen += 1
        if kind == "line":
            pair = [tuple(numbers(item, "start")), tuple(numbers(item, "end"))]
            points += pair
            ends.append(pair)
        elif kind == "arc":
            pair, sampled = arc_points(item)
            points += sampled
            ends.append(pair)
        elif kind == "rect":
            points += [tuple(numbers(item, "start")), tuple(numbers(item, "end"))]
            closed += 1
        elif kind == "circle":
            (cx, cy), rim = numbers(item, "center"), numbers(item, "end")
            r = math.dist((cx, cy), rim)
            points += [(cx - r, cy - r), (cx + r, cy + r)]
            closed += 1
        elif kind == "poly":
            points += [tuple(map(float, p)) for p in re.findall(r"\(xy ([-\d.]+) ([-\d.]+)\)", item)]
            closed += 1
        else:
            raise AssertionError(f"{path}: {kind} on Edge.Cuts")
    assert seen == len(EDGE.findall(text)), f"{path}: Edge.Cuts item in a form this test does not read"
    # Chain loose lines and arcs into contours by shared end points.
    parent: dict[tuple, tuple] = {}
    cells: dict[tuple, list] = {}

    def root(p):
        while parent[p] != p:
            parent[p] = p = parent[parent[p]]
        return p

    def node(p):
        if p not in parent:
            parent[p] = p
            cell = (round(p[0] / 0.004), round(p[1] / 0.004))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for other in cells.get((cell[0] + dx, cell[1] + dy), []):
                        if math.dist(other, p) < 0.002:
                            parent[root(other)] = root(p)
            cells.setdefault(cell, []).append(p)
        return p

    for a, b in ends:
        parent[root(node(a))] = root(node(b))
    contours = closed + len({root(p) for p in parent})

    drills = []
    for match in re.finditer(r"\((?:footprint|module)\s", text):
        block = balanced(text, match.start())
        at = numbers(block, "at")
        turn = math.radians(at[2] if len(at) > 2 else 0)
        for pad in re.finditer(r"\(pad ", block):
            body = balanced(block, pad.start())
            drill = re.search(r"\(drill (oval )?([\d.]+)(?: ([\d.]+))?", body)
            if not drill:
                continue
            place = numbers(body, "at")
            x, y = place[:2]
            w = float(drill.group(2))
            h = float(drill.group(3)) if drill.group(3) else w
            angle = math.radians(place[2] if len(place) > 2 else 0)
            # Size of the hole along the board's X and Y.
            assert abs(math.sin(2 * angle)) < 1e-6 or w == h, f"{path}: slot at an odd angle"
            if abs(math.sin(angle)) > 0.5:
                w, h = h, w
            drills.append((at[0] + x * math.cos(turn) + y * math.sin(turn), at[1] - x * math.sin(turn) + y * math.cos(turn), w, h))
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return {"box": (min(xs), min(ys), max(xs), max(ys)), "contours": contours, "drills": drills}


NATIVE = {m["source"]: native(m["source"]) for _, m in BOARDS}


def extent(ring):
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


class Geometry(unittest.TestCase):
    def each(self):
        for _, record in BOARDS:
            yield record, MODELS[record["model"]], NATIVE[record["source"]]

    def test_bounds(self):
        for record, model, board in self.each():
            with self.subTest(record["source"]):
                x0, y0, x1, y1 = board["box"]
                points = [p for n in model.doc["nodes"][1:] for p in model.geometry(n)[0]]
                for axis, half in enumerate(((x1 - x0) / 2, (y1 - y0) / 2, 0.8)):
                    self.assertAlmostEqual(max(p[axis] for p in points), half, delta=0.011)
                    self.assertAlmostEqual(min(p[axis] for p in points), -half, delta=0.011)
                self.assertAlmostEqual(record["centreMm"][0], (x0 + x1) / 2, delta=0.011)
                self.assertAlmostEqual(record["centreMm"][1], (y0 + y1) / 2, delta=0.011)

    def test_holes(self):
        for record, model, board in self.each():
            with self.subTest(record["source"]):
                cx, cy = record["centreMm"]
                self.assertEqual(record["drills"], len(board["drills"]))
                for side in ("~front", "~back"):
                    openings = [extent(r) for r in model.loops(model.node(side))[1:]]
                    self.assertEqual(len(openings), board["contours"] - 1 + len(board["drills"]))
                    for x, y, w, h in board["drills"]:
                        wanted = (x - cx - w / 2, cy - y - h / 2, x - cx + w / 2, cy - y + h / 2)
                        miss = min(max(abs(a - b) for a, b in zip(wanted, o)) for o in openings)
                        self.assertLess(miss, 0.03, f"no opening for the drill at {x}, {y}")

    def test_faces_look_outward_and_artwork_is_not_flipped(self):
        for record, model, _ in self.each():
            with self.subTest(record["source"]):
                for side, sign in (("~front", 1), ("~back", -1)):
                    node = model.node(side)
                    points, triangles = model.geometry(node)
                    for a, b, c in triangles:
                        (ax, ay, _), (bx, by, _), (dx, dy, _) = points[a], points[b], points[c]
                        self.assertGreaterEqual(((bx - ax) * (dy - ay) - (by - ay) * (dx - ax)) * sign, -1e-6)
                    uv = model.uv(node)
                    self.assertEqual(uv is not None, record["artwork"][side[1:]])
                    # Native X to the right and native Y down, on both faces.
                    width, height, _ = record["dimensionsMm"]
                    for (x, y, _), (u, v) in zip(points, uv or []):
                        self.assertAlmostEqual(u, x / width + 0.5, delta=1e-4)
                        self.assertAlmostEqual(v, 0.5 - y / height, delta=1e-4)

    def test_no_decoder_needed(self):
        for _, model, _ in self.each():
            self.assertNotIn("extensionsUsed", model.doc)


class Stages(unittest.TestCase):
    def test_stack_axes_line_up(self):
        for entry in (e for e in MANIFEST_DATA["items"] if e["kind"] == "layered"):
            with self.subTest(entry["id"]):
                stage = json.loads((OUTPUT / entry["stage"]).read_text())
                axes = []
                for number, (source, record) in enumerate(zip(stage["sources"], entry["models"], strict=True)):
                    x, y, z = source["position"]
                    self.assertAlmostEqual(z, -number * (1.6 + entry["gapMm"]), places=3)
                    rings = [extent(r) for r in MODELS[record["model"]].loops(MODELS[record["model"]].node("~front"))[1:]]
                    axes.append([((a + c) / 2 + x, (b + d) / 2 + y) for a, b, c, d in rings
                                       if abs(c - a - 3.2) < 0.03 and abs(d - b - 3.2) < 0.03])
                for own in axes:
                    shared = [p for p in own if min(math.dist(p, q) for q in axes[0]) < 0.01]
                    self.assertEqual(len(shared), 4, "the four screw axes must pass through every board")

    def test_documented_layer_colours(self):
        for entry in (e for e in MANIFEST_DATA["items"] if e["kind"] == "layered"):
            with self.subTest(entry["id"]):
                folder = ROOT / entry["models"][0]["source"]
                readme = next(p / "README.md" for p in folder.parents if (p / "README.md").exists()).read_text()
                rows = re.findall(r"^\| (\d+) \| [^|]+ \| (\w+) \|", readme, re.M)
                self.assertEqual([(str(n + 1), m["appearance"]["mask"]["name"]) for n, m in enumerate(entry["models"])],
                                 [(n, c.lower()) for n, c in rows][:len(entry["models"])])


class Check(unittest.TestCase):
    """The fast check must notice what it exists for."""

    def test_current(self):
        self.assertEqual(problems(MANIFEST_DATA), [])

    def test_missing_item(self):
        changed = copy.deepcopy(MANIFEST_DATA)
        gone = changed["items"].pop()["id"]
        self.assertIn(f"{gone}: no model", problems(changed))

    def test_stale_source(self):
        changed = copy.deepcopy(MANIFEST_DATA)
        changed["items"][0]["models"][0]["sourceSha256"] = "0" * 64
        self.assertTrue(any("changed after the model was made" in p for p in problems(changed)))

    def test_every_panel_directory_is_covered(self):
        directories = {p.name for p in (ROOT / "panels").iterdir() if p.is_dir()}
        covered = {i["directory"].split("/")[1] for i in items() if i["directory"].startswith("panels/")}
        self.assertEqual(directories - covered, {"art-grouped-lowers"})


if __name__ == "__main__":
    unittest.main()
