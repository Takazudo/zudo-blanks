"""Fast checks without KiCad: provenance, resolver cases, orientation, records.

Run with: python -m unittest discover -s artwork-resources/zudo-long-cat/scripts
"""
from __future__ import annotations

import hashlib
import json
import re
import unittest
import zipfile

import shapely
from shapely.affinity import scale
from shapely.geometry import MultiPolygon, Point, box

from adapt import BOARD_H, BOARD_W, PRODUCTS, ROOT, SLOTS
from build_boards import build_text, without_holes
from cam import drill_records
from fabricate import RULE, build_face, drills, grow, separate, settle, trim_gold, trim_zone
from svg_regions import BLACK, GOLD, WHITE, resolve_svg

REPO = ROOT.parents[1]
ORDER = REPO / "orders/2026-12-24--zudo-long-cat"
PAIRS = {"god": ("25M", "25M-06"), "screw": ("04C", "04C-01"), "uneri": ("03B", "03B-03"), "drops": ("22B", "22B-17"),
         "earth": ("21C", "21C-09"), "stars": ("27A", "27A-03"), "crystal": ("29C", "29C-09")}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def art(body, defs=""):
    return resolve_svg(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><defs>{defs}</defs>'
                       f'<rect x="0" y="0" width="100" height="100" fill="{BLACK}"/>{body}</svg>')[:2]


class Provenance(unittest.TestCase):
    def test_archive_checksums(self):
        for line in (ROOT / "SHA256SUMS").read_text().splitlines():
            digest, name = line.split(maxsplit=1)
            self.assertEqual(sha(ROOT / name.lstrip("*")), digest, name)

    def test_pairs_and_artwork_hashes(self):
        panels = {p["name"].rsplit("-", 1)[1]: p for p in json.loads((ROOT / "manifest.json").read_text())["panels"]}
        self.assertEqual(tuple(panels), PRODUCTS)
        for name, (front, back) in PAIRS.items():
            self.assertEqual((panels[name]["front_id"], panels[name]["back_id"]), (front, back))
            for face in ("front", "back"):
                self.assertEqual(sha(ROOT / panels[name][face]["path"]), panels[name][face]["sha256"])

    def test_mechanical_reference_is_unchanged(self):
        reference = json.loads((ROOT / "reference/mounting.json").read_text())
        for name, digest in reference["reference_sha256"].items():
            self.assertEqual(sha(REPO / name), digest, name)
        self.assertEqual(tuple(tuple(s["center_front_mm"]) for s in reference["rail_slots"]), SLOTS["front"])
        self.assertEqual(tuple(tuple(s["center_in_rear_view_mm"]) for s in reference["rail_slots"]), SLOTS["back"])
        self.assertEqual(drill_records(REPO / "panels/alumi-blanks-v1-3U-6hp/gerber/6hp-NPTH.drl"),
                         reference["excellon_reference_records"])


class ResolverCases(unittest.TestCase):
    def test_annulus_keeps_a_black_centre(self):
        _, gold = art(f'<circle cx="50" cy="50" r="20" fill="{GOLD}"/><circle cx="50" cy="50" r="8" fill="{BLACK}"/>')
        self.assertFalse(gold.contains(Point(50, 50)))
        self.assertEqual([len(p.interiors) for p in gold.geoms], [1])
        pieces = without_holes(gold)
        self.assertTrue(all(not p.interiors for p in pieces))
        self.assertLess(shapely.union_all(pieces).symmetric_difference(gold).area, 1e-6)

    def test_white_over_gold_then_black(self):
        white, gold = art(f'<rect x="10" y="10" width="60" height="60" fill="{GOLD}"/>'
                          f'<rect x="20" y="20" width="60" height="60" fill="{WHITE}"/>'
                          f'<rect x="30" y="30" width="10" height="10" fill="{BLACK}"/>')
        self.assertAlmostEqual(gold.area, 3600 - 2500, places=6)
        self.assertAlmostEqual(white.area, 3600 - 100, places=6)
        self.assertEqual(white.intersection(gold).area, 0)

    def test_nested_masks(self):
        defs = ('<mask id="outer" maskUnits="userSpaceOnUse" x="0" y="0" width="100" height="100">'
                '<rect x="0" y="0" width="100" height="100" fill="white"/><rect x="0" y="0" width="50" height="100" fill="#000"/></mask>'
                '<mask id="inner" maskUnits="userSpaceOnUse" x="0" y="0" width="100" height="100">'
                '<rect x="0" y="0" width="100" height="100" fill="white"/><rect x="0" y="0" width="100" height="50" fill="#000"/></mask>')
        _, gold = art(f'<g mask="url(#outer)"><g mask="url(#inner)"><rect x="0" y="0" width="100" height="100" fill="{GOLD}"/></g></g>', defs)
        self.assertEqual(gold.bounds, (50, 50, 100, 100))

    def test_clipped_path(self):
        defs = '<clipPath id="c"><rect x="0" y="0" width="30" height="100"/></clipPath>'
        _, gold = art(f'<g clip-path="url(#c)"><path d="M0 50 H100" fill="none" stroke="{GOLD}" stroke-width="10"/></g>', defs)
        self.assertEqual(gold.bounds, (0, 45, 30, 55))

    def test_crossing_ribbon_keeps_the_upper_one(self):
        _, gold = art(f'<path d="M0 50 H100" fill="none" stroke="{GOLD}" stroke-width="10"/>'
                      f'<path d="M50 0 V100" fill="none" stroke="{BLACK}" stroke-width="20"/>'
                      f'<path d="M50 0 V100" fill="none" stroke="{GOLD}" stroke-width="10"/>')
        self.assertEqual(len(gold.geoms), 3)
        self.assertTrue(gold.contains(Point(50, 50)))
        self.assertFalse(gold.contains(Point(42, 50)))

    def test_unknown_colour_is_an_error(self):
        with self.assertRaises(ValueError):
            art('<rect x="1" y="1" width="5" height="5" fill="#ff0000"/>')


class WidthAndGap(unittest.TestCase):
    everywhere = box(-10, -10, 10, 10)

    def test_tiny_island_and_thin_strip(self):
        dot, sliver = Point(0, 0).buffer(0.2), box(2, 0, 2.1, 1)
        _, kept, _ = settle(MultiPolygon([dot, sliver]), self.everywhere, 0.256, 0.256)
        self.assertEqual(len(kept.geoms), 1)
        self.assertGreater(kept.intersection(dot).area / dot.area, 0.99)

    def test_close_neighbours_are_separated_not_merged(self):
        line, dot = box(0, 0, 4, 0.5), Point(2, 0.5 + 0.2 + 0.3).buffer(0.3)
        region = MultiPolygon([line, dot])
        fixed, done, left = separate(region, 0.256, 0.256)
        self.assertEqual((done, left, len(fixed.geoms)), (1, 0, 2))
        _, final, _ = settle(region, self.everywhere, 0.256, 0.256)
        self.assertEqual(len(final.geoms), 2)
        self.assertGreaterEqual(final.geoms[0].distance(final.geoms[1]), 0.25)


class Boards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.faces = {(n, f): build_face(n, f) for n in PRODUCTS for f in ("front", "back")}

    def test_committed_boards_match_the_generator(self):
        for name in PRODUCTS:
            path = REPO / f"panels/art-zudo-long-cat-{name}/zudo-long-cat-{name}.kicad_pcb"
            text = build_text(name, self.faces[name, "front"], self.faces[name, "back"])[0]
            self.assertTrue(path.read_text() == text, f"{name}: rerun build_boards.py")

    def test_separate_gold_shapes_are_not_joined(self):
        for key, face in self.faces.items():
            shapes = [p for p in face.gold_art.geoms if p.area > 0.02]
            tree = shapely.STRtree(shapes)
            for part in face.mask.geoms:
                parents = [shapes[i] for i in tree.query(part) if shapes[i].intersection(part).area > 0.01]
                for i, a in enumerate(parents):
                    near = min((a.distance(b) for j, b in enumerate(parents) if j != i), default=0)
                    # Numerical seams inside one drawn stroke are far below any visible gap.
                    self.assertLess(near, 0.01, f"{key} joined shapes near {part.bounds}")

    def test_board_stores_the_back_reflected_once(self):
        flip = lambda g: scale(g, -1, 1, origin=(BOARD_W / 2, 0))
        self.assertLess(flip(drills("back")).symmetric_difference(drills("front")).area, 1e-9)
        for name in PRODUCTS:
            text = (REPO / f"panels/art-zudo-long-cat-{name}/zudo-long-cat-{name}.kicad_pcb").read_text()
            for layer, face, expected in (("F.Mask", "front", lambda g: g), ("B.Mask", "back", flip)):
                stored = shapely.union_all([
                    shapely.Polygon([tuple(map(float, xy)) for xy in re.findall(r"\(xy (\S+) (\S+)\)", block)])
                    for block in re.findall(r"\t\(gr_poly\n(.*?)\n\t\)\n", text, re.S) if f'(layer "{layer}")' in block])
                gold = self.faces[name, face].gold_art
                right, wrong = (stored.intersection(g).area / stored.union(g).area for g in (expected(gold), flip(expected(gold))))
                self.assertGreater(right, 0.8, f"{name} {layer}")
                self.assertGreater(right, wrong + 0.2, f"{name} {layer}")

    def test_trim_is_complete_and_clear_of_the_artwork(self):
        for (name, face), result in self.faces.items():
            gold = trim_gold(face)
            self.assertLess(gold.difference(result.mask.buffer(0.003)).area, 0.03, (name, face))
            art = result.mask.difference(grow(trim_zone(face), -0.02))
            self.assertGreaterEqual(art.distance(gold), 0.25, (name, face))
            self.assertGreaterEqual(result.silk.distance(gold) if face == "front" else 1, 0.25, name)

    def test_series_footprint_keeps_the_native_drill(self):
        ours = (ROOT / "footprints/zudo-long-cat.pretty/rail-slot-10.28x3.2-tight-mask.kicad_mod").read_text()
        native = (REPO / "footprints/kicad/zudo-blanks.pretty/modular-3M-screw-hole-size2-alumi-0604.kicad_mod").read_text()
        drill = re.compile(r"\(at 0 0 90\)|\(drill oval [^)]*\)")
        self.assertEqual(drill.findall(ours), drill.findall(native))
        self.assertIn("(size 3.2 10.28)", ours)

    def test_no_long_channel_is_filled(self):
        # Small corner fills are expected. A drawn dividing line must stay open.
        for key, face in self.faces.items():
            for item in face.log["blackGapsClosedBelowMinimumWeb"]["largest"]:
                self.assertLess(item["areaMm2"], 0.16, f"{key} {item}")

    def test_layer_limits(self):
        edge = box(0, 0, BOARD_W, BOARD_H).exterior
        for key, face in self.faces.items():
            holes = drills(key[1])
            self.assertGreaterEqual(face.copper.distance(edge), RULE["copperToEdgeOrDrill"] - 1e-3, key)
            self.assertGreaterEqual(face.copper.distance(holes), RULE["copperToEdgeOrDrill"] - 1e-3, key)
            self.assertGreaterEqual(face.mask.distance(holes), RULE["decorativeMaskToSlotOpening"] - 1e-3, key)
            self.assertLess(face.mask.buffer(RULE["copperUnderMaskMargin"]).difference(face.copper).area, 1e-3, key)
            if key[1] == "back":
                self.assertTrue(face.silk.is_empty)
            else:
                self.assertGreaterEqual(face.silk.distance(face.mask), RULE["silkToMaskOpening"] - 1e-3, key)
                self.assertGreaterEqual(face.silk.distance(holes), RULE["silkToEdge"] - 1e-3, key)


class Records(unittest.TestCase):
    def test_verification_covers_the_committed_files(self):
        index = json.loads((ROOT / "validation/verification.json").read_text())
        self.assertEqual(index["outcome"], "pass")
        self.assertEqual(index["policySha256"], sha(ROOT / "manufacturing/policy.json"))
        self.assertEqual(set(index["boards"]), {f"zudo-long-cat-{p}" for p in PRODUCTS})
        render = json.loads((ROOT / "validation/render-comparison.json").read_text())
        self.assertEqual(render["outcome"], "pass")
        self.assertEqual(render["boardSha256"], {n: r["board"]["sha256"] for n, r in index["boards"].items()})
        order = json.loads((ORDER / "order.json").read_text())
        self.assertEqual([line["gerbers"] for line in order["lines"]], [f"gerbers/zudo-long-cat-{p}-gerbers.zip" for p in PRODUCTS])
        sums = {line["gerbers"].split("/")[1]: line["gerbersSha256"] for line in order["lines"]}
        for name, record in index["boards"].items():
            self.assertEqual(sha(REPO / record["board"]["path"]), record["board"]["sha256"])
            self.assertEqual((record["drc"]["violations"], record["drc"]["unconnected"]), (0, 0))
            package = ORDER / "gerbers" / record["package"]["file"]
            self.assertEqual(sha(package), record["package"]["sha256"])
            self.assertEqual(sums[package.name], record["package"]["sha256"])
            with zipfile.ZipFile(package) as archive:
                self.assertEqual({n: hashlib.sha256(archive.read(n)).hexdigest() for n in archive.namelist()},
                                 {n: f["sha256"] for n, f in record["package"]["files"].items()})

    def test_native_projects(self):
        for name in PRODUCTS:
            folder = REPO / f"panels/art-zudo-long-cat-{name}"
            self.assertEqual({p.name for p in folder.iterdir() if p.suffix not in (".kicad_prl", ".lck")},
                             {f"zudo-long-cat-{name}.kicad_pcb", f"zudo-long-cat-{name}.kicad_pro", "fp-lib-table", "README.md"})
            rules = json.loads((folder / f"zudo-long-cat-{name}.kicad_pro").read_text())["board"]["design_settings"]
            self.assertEqual([k for k, v in rules["rule_severities"].items() if v != "error"], [])
            self.assertEqual(rules.get("drc_exclusions", []), [])


if __name__ == "__main__":
    unittest.main()
