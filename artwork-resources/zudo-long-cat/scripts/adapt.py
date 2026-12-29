"""Adapt the approved 350 x 1360 artwork to the 3U 6HP proportion.

The approved band keeps its scale and position. The frame grows by 40 units
above and about 99 units below, and only the lower body, running patterns and a
few background fillers are continued into the new space. Approved files are read
only; results go to manufacturing/adapted/.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from svg_regions import BLACK, GOLD

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PRODUCTS = ("god", "screw", "uneri", "drops", "earth", "stars", "crystal")
BOARD_W, BOARD_H = 30.0, 128.5
SCALE = BOARD_W / 350            # mm per artwork unit
TOP = 40.0                       # units added above the approved frame
HEIGHT = BOARD_H / SCALE         # 1499.1667 units
BOTTOM = HEIGHT - TOP            # lower edge in approved coordinates
SLOT_SIZE = (10.28, 3.2)          # mm, overall
SLOTS = {"front": ((10.16, 3.0), (19.84, 125.5)), "back": ((19.84, 3.0), (10.16, 125.5))}
TRIM = json.loads((ROOT / "manufacturing/policy.json").read_text())["trimMm"]
REAR_MARGIN = 7.0                # rear artwork border of the approved proof

STAR = ("M0 -24 Q2.5 -3 21 0 Q2.5 3 0 24 Q-2.5 3 -21 0 Q-2.5 -3 0 -24Z")
CLEARANCE = re.compile(r'<g (?:id="corner-sample-\d" class="display-only-corner-clearance"|'
                       r'class="display-only-corner-clearance" id="corner-sample-\d")>\s*<circle[^>]*/>\s*</g>')


def star(x, y, scale):
    return (f'<g transform="translate({x} {y})"><g transform="scale({scale})"><path d="{STAR}" fill="#dba441" '
            'stroke="#dba441" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/></g></g>')


def dot(x, y, r):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="#dba441" stroke="none" stroke-width="0"/>'


class Edit:
    def __init__(self, text):
        self.text, self.log = text, []

    def swap(self, old, new, count, why=None):
        found = self.text.count(old)
        if found != count:
            raise ValueError(f"Expected {count} matches, found {found}: {old[:70]}")
        self.text = self.text.replace(old, new)
        if why:
            self.log.append(why)

    def before(self, marker, addition, why):
        self.swap(marker, addition + marker, 1, why)

    def sub(self, pattern, new, count, why):
        self.text, n = re.subn(pattern, new, self.text)
        if n != count:
            raise ValueError(f"Expected {count} matches, found {n}: {pattern[:70]}")
        self.log.append(why)


def frame(edit, face):
    """Replace the proof frame, outer clip and preview-only mounting circles."""
    edit.swap('width="350" height="1360" viewBox="0 0 350 1360"',
              f'width="350" height="{HEIGHT:.4f}" viewBox="0 {-TOP:g} 350 {HEIGHT:.4f}"', 1,
              "Frame extended from 1360 to 1499.17 units (40 above, 99.17 below) at unchanged scale to reach 30 x 128.5 mm.")
    full = f'<rect x="0" y="{-TOP:g}" width="350" height="{HEIGHT:.4f}"'
    if face == "front":
        edit.swap('<rect x="0" y="0" width="350" height="1360"', full, 2)
    else:
        edit.swap('<rect x="0" y="0" width="350" height="1360"', full, 1)
        m = REAR_MARGIN
        edit.swap('<rect x="7" y="7" width="336" height="1346"',
                  f'<rect x="{m:g}" y="{m - TOP:g}" width="336" height="{HEIGHT - 2 * m:.4f}"', 1)
        edit.sub(CLEARANCE, "", 4, "Four display-only corner screw circles removed; the board uses two rail slots.")
    edit.text = re.sub(r' rx="[67]"', ' rx="0"', edit.text)


BODY = "Lower body continued along its own tangent to the new bottom edge."


def god_front(e):
    e.swap("V1310 M25 300V1320", "V1409 M25 300V1419", 2,
           "Four side rails lengthened by 99 units so their ends keep the approved distance from the bottom edge.")


def screw_front(e):
    e.swap("C316 1363.7 34 1344.3 34 1451", "C316 1363.7 34 1344.3 34 1451 C34 1551 316 1530 316 1640", 7,
           "Ribbon continued behind the body after the fourth forward turn.")
    e.swap('<rect width="350" height="1360" fill="white"/>',
           f'<rect x="0" y="{-TOP:g}" width="350" height="{HEIGHT:.4f}" fill="white"/>', 1)
    e.swap('maskUnits="userSpaceOnUse" x="0" y="0" width="350" height="1360"',
           f'maskUnits="userSpaceOnUse" x="0" y="{-TOP:g}" width="350" height="{HEIGHT:.4f}"', 1)
    e.swap("S191 1082 93 1375 H238 C325 1110",
           "S191 1082 93 1375 C 77 1423 63 1447 57 1470 H207 C 212 1447 222 1423 238 1375 C325 1110", 2, BODY)


def uneri_front(e):
    e.swap("216 1248 C216 1286 123 1296 123 1360\"", "216 1248 C216 1286 123 1296 123 1360 C123 1402 110 1432 106 1475\"", 4)
    e.swap("305 1248 C305 1310 219 1329 219 1360\"", "305 1248 C305 1310 219 1329 219 1360 C219 1402 206 1432 202 1475\"", 4,
           "Both double traces continue from their end tangent into the new lower band.")
    e.swap("123 1296 123 1360 L219 1360 C219 1329",
           "123 1296 123 1360 C123 1402 110 1432 106 1475 L202 1475 C206 1432 219 1402 219 1360 C219 1329", 1, BODY)
    e.text = e.text.replace("</g></svg>", star(303, 1378, 0.5) + "</g></svg>")
    e.log.append("One small background star added in the new lower band.")


def drops_front(e):
    e.swap("S31 1228 110 1380 H249 C148 1189",
           "S31 1228 110 1380 C 131 1420 150 1445 155 1470 H296 C 290 1445 270 1420 249 1380 C148 1189", 2, BODY)
    e.before('<g transform="translate(175 410)"><g transform="rotate(-10)"><ellipse',
             star(58, 1392, 0.6) + dot(92, 1428, 4), "One star and one dot added in the new lower band.")


def earth_front(e):
    e.swap("Q147 1056 65 1388 L215 1388 C305 982",
           "Q147 1056 65 1388 C 56 1424 50 1447 46 1470 L197 1470 C 201 1447 207 1424 215 1388 C305 982", 2, BODY)
    # The hairline between two landmasses is 0.05 to 0.2 mm wide in the proof.
    e.swap("M69-158L124-162L165-113L129-66", "M69-158L120.9-159.1L163.6-111.6L129-66", 1,
           "Black line between the two right-hand landmasses widened to 0.26 mm so that they stay visibly divided.")
    e.log.append("More of the existing low globe becomes visible in the new lower band; its position is unchanged.")


def stars_front(e):
    e.swap("C132 1179 108 1239 137 1380 H267 C223 1159",
           "C132 1179 108 1239 137 1380 C 144 1414 156 1445 162 1470 H288 C 283 1445 274 1415 267 1380 C223 1159", 2, BODY)
    e.before('<path d="M-21 524', star(62, 1378, 0.5) + dot(98, 1424, 4) + star(320, 1362, 0.4),
             "Two stars and one dot added in the new lower band. The nine meteors are unchanged.")


def crystal_front(e):
    e.swap("Q133 1230 111 1384 H232 Q247 1261",
           "Q133 1230 111 1384 C 106 1419 102 1445 100 1470 H223 C 225 1445 228 1417 232 1384 Q247 1261", 2, BODY)
    quartz = re.search(r'<g transform="translate\(64 1232\)"><g transform="rotate\(16\)">.*?</g></g></g>', e.text)[0]
    copy = quartz.replace("translate(64 1232)", "translate(49 1384)").replace("rotate(16)", "rotate(-12)").replace(
        "scale(0.81)", "scale(0.74)")
    e.text = e.text.replace("</g></svg>", copy + star(312, 1366, 0.42) + "</g></svg>")
    e.log.append("One quartz and one star of the existing kind added in the new lower band.")


def god_back(e):
    start = e.text.index('<g transform="translate(0 983)">')
    end = e.text.index('<g transform="translate(0 1283)">')
    tile = e.text[start:end].replace("translate(0 983)", "translate(0 1583)")
    close = e.text.index("</g></svg>") if "</g></svg>" in e.text else None
    if close is None:
        raise ValueError("Unexpected rear document end")
    e.text = e.text[:close] + tile + e.text[close:]
    e.log.append("The alternating sun repeat continues with one more partial sun at the lower side edge.")


def screw_back(e):
    e.sub(r'<path [^>]*stroke-width="-[\d.]+"[^>]*/>', "", 3,
          "Three source strokes with invalid negative widths dropped; the approved picture does not show them, although some browsers draw a hairline.")
    e.sub(r'(?<=<g transform="translate\(0 0\)">)(<g transform="translate\(90 127\)">.*?</g>)<g transform="translate\(260 -17\)">.*?</g>',
          r"\1", 1, "Star at the extreme top omitted: the upper rail slot takes its place.")


def uneri_back(e):
    """The seven strands are 175 + 132 sin(theta(y) + 0.32 k); continue them."""
    theta = lambda y: 0.0132786 * y + 1.24835936 * math.sin(0.0048 * y) - 0.00296849 * math.cos(0.0048 * y) + 0.00335513
    k = -1

    def extend(match):
        nonlocal k
        k += 1
        pts = [tuple(map(float, p.split())) for p in re.split(r"[ML]", match[1]) if p.strip()]

        def tail(y0, x0, ys):
            shift = x0 - (175 + 132 * math.sin(theta(y0) + 0.32 * k))
            return [(175 + 132 * math.sin(theta(y) + 0.32 * k) + shift, y) for y in ys]
        head = tail(pts[0][1], pts[0][0], [-58 + 3 * i for i in range(11)])
        foot = tail(pts[-1][1], pts[-1][0], [1388 + 3 * i for i in range(31)])
        return '<path d="M' + " L".join(f"{x:.2f} {y:.2f}" for x, y in head + pts + foot) + '"'
    e.text, n = re.subn(r'<path d="M([^"]*)"', extend, e.text)
    if n != 7:
        raise ValueError(n)
    e.log.append("Seven strands continued with the same phase law above and below the approved band.")


def drops_back(e):
    e.before('<g transform="translate(302 1288)">', star(291, 1392, 0.6) + dot(318, 1432, 4),
             "One star and one dot added in the new lower band. Existing arcs continue without change.")


def earth_back(e):
    e.log.append("More of both existing globes becomes visible; their positions are unchanged.")


def stars_back(e):
    e.before('<circle cx="145" cy="1251" r="9"', star(312, 1388, 0.62) + star(226, 1418, 0.42) + dot(140, 1364, 5),
             "Two stars and one dot added in the new lower band. The nine meteor cores are unchanged.")


def crystal_back(e):
    e.log.append("The existing quartz rows at the top and bottom become fully visible.")


EDITS = {f"{name}_{face}": globals()[f"{name}_{face}"] for name in PRODUCTS for face in ("front", "back")}


def trim(edit, face):
    """Gold slot outlines and top and bottom borders, sized as on Fault Line layer 1.

    Each starts with a black shape that keeps the artwork clear of the new gold.
    """
    mm = lambda v: v / SCALE
    t = TRIM

    def bar(x, y, w, h, colour, radius=0):
        corner = f' rx="{mm(radius):.4f}"' if radius else ""
        return f'<rect x="{mm(x):.4f}" y="{mm(y) - TOP:.4f}" width="{mm(w):.4f}" height="{mm(h):.4f}"{corner} fill="{colour}"/>'

    def around(centre, grow, colour):
        w, h = SLOT_SIZE[0] + 2 * grow, SLOT_SIZE[1] + 2 * grow
        return bar(centre[0] - w / 2, centre[1] - h / 2, w, h, colour, h / 2)

    ring_in, ring_out = t["slotGap"], t["slotGap"] + t["slotRing"]
    band = t["borderInset"] + t["borderWidth"] + t["artGap"]
    border = BOARD_W - 2 * t["borderInset"]
    shapes = [bar(0, 0, BOARD_W, band, BLACK), bar(0, BOARD_H - band, BOARD_W, band, BLACK)]
    shapes += [around(c, ring_out + t["artGap"], BLACK) for c in SLOTS[face]]
    shapes += [bar(t["borderInset"], y, border, t["borderWidth"], GOLD)
               for y in (t["borderInset"], BOARD_H - t["borderInset"] - t["borderWidth"])]
    shapes += [around(c, ring_out, GOLD) for c in SLOTS[face]] + [around(c, ring_in, BLACK) for c in SLOTS[face]]
    head, _, tail = edit.text.rpartition("</svg>")
    edit.text = head + "".join(shapes) + "</svg>" + tail
    edit.log.append("Gold outline added around both rail slots, and a gold border along the top and bottom edges. "
                    "Artwork stops 0.28 mm before them.")


def adapted(name, face, with_trim=True):
    source = (ROOT / f"artwork/zudo-long-cat-{name}/{face}.svg").read_text()
    edit = Edit(source)
    frame(edit, face)
    EDITS[f"{name}_{face}"](edit)
    if with_trim:
        trim(edit, face)
    return edit.text, edit.log


def main():
    out = ROOT / "manufacturing/adapted"
    out.mkdir(parents=True, exist_ok=True)
    for name in PRODUCTS:
        for face in ("front", "back"):
            text, _ = adapted(name, face)
            (out / f"zudo-long-cat-{name}-{face}.svg").write_text(text + ("" if text.endswith("\n") else "\n"))


if __name__ == "__main__":
    main()
