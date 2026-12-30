"""Resolve the Long Cat SVG subset into disjoint planar colour regions.

Primitives are flattened, strokes expanded, clips and masks applied, and shapes
painted in document order. Later paint removes earlier paint, so no copper or
silkscreen survives underneath a black overprint. Unsupported input is an error.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import shapely
from lxml import etree
from shapely.affinity import affine_transform
from shapely.geometry import LinearRing, LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union

BLACK, WHITE, GOLD = "#131415", "#fffef8", "#dba441"
FLAT = 0.012  # flattening tolerance in artwork units (about 1 um on the board)
EMPTY = MultiPolygon()
IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
KNOWN_ATTRS = {
    "id", "class", "d", "cx", "cy", "r", "rx", "ry", "x", "y", "width", "height", "fill",
    "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "transform", "clip-path",
    "mask", "maskUnits", "viewBox",
}


def multiply(m, n):
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + c * B, b * A + d * B, a * C + c * D, b * C + d * D, a * E + c * F + e, b * E + d * F + f)


def parse_transform(text):
    matrix = IDENTITY
    consumed = re.sub(r"(translate|rotate|scale)\(([^)]*)\)", "", text).strip(" ,")
    if consumed:
        raise ValueError(f"Unsupported transform: {text}")
    for name, args in re.findall(r"(translate|rotate|scale)\(([^)]*)\)", text):
        v = [float(x) for x in NUM.findall(args)]
        if name == "translate":
            step = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif name == "scale":
            step = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        else:
            if len(v) != 1:
                raise ValueError("rotate(angle cx cy) is not used by this artwork")
            t = math.radians(v[0])
            step = (math.cos(t), math.sin(t), -math.sin(t), math.cos(t), 0, 0)
        matrix = multiply(matrix, step)
    return matrix


def similarity_scale(m):
    a, b, c, d, _, _ = m
    s1, s2 = math.hypot(a, b), math.hypot(c, d)
    if abs(s1 - s2) > 1e-9 or abs(a * c + b * d) > 1e-9:
        raise ValueError("Stroked artwork needs a similarity transform")
    return s1


def _curve(points, tol):
    """Uniformly subdivide a quadratic or cubic with a second-difference bound."""
    p = points
    n = len(p) - 1
    dd = max(math.hypot(p[i][0] - 2 * p[i + 1][0] + p[i + 2][0], p[i][1] - 2 * p[i + 1][1] + p[i + 2][1])
             for i in range(n - 1))
    steps = max(1, math.ceil(math.sqrt(n * (n - 1) * dd / (8 * tol))))
    out = []
    for k in range(1, steps + 1):
        t = k / steps
        q = list(p)
        while len(q) > 1:
            q = [(u[0] + (v[0] - u[0]) * t, u[1] + (v[1] - u[1]) * t) for u, v in zip(q, q[1:])]
        out.append(q[0])
    out[-1] = p[-1]
    return out


def parse_path(d, tol):
    """Return [(points, closed)] for M L H V C S Q Z, absolute and relative."""
    tokens = re.findall(r"[A-Za-z]|" + NUM.pattern, d)
    if re.sub(r"[A-Za-z]|" + NUM.pattern + r"|[\s,]", "", d):
        raise ValueError(f"Unsupported path text: {d[:60]}")
    subpaths, pts = [], []
    x = y = sx = sy = 0.0
    command, previous, control, i = None, None, None, 0

    def take(count):
        nonlocal i
        values = [float(t) for t in tokens[i:i + count]]
        if len(values) != count:
            raise ValueError("Truncated path data")
        i += count
        return values

    while i < len(tokens):
        if tokens[i].isalpha():
            command = tokens[i]
            i += 1
        elif command in ("Z", "z", None):
            raise ValueError("Path data after closepath without a command")
        up, rel = command.upper(), command.islower()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if up == "Z":
            subpaths.append((pts, True))
            x, y = sx, sy
            pts = []
            previous = "Z"
            continue
        if up == "M":
            a, b = take(2)
            if len(pts) > 1:
                subpaths.append((pts, False))
            x, y = sx, sy = ox + a, oy + b
            pts = [(x, y)]
            command = "l" if rel else "L"
            previous = "M"
            continue
        if not pts:
            pts = [(x, y)]
        if up == "L":
            a, b = take(2)
            x, y = ox + a, oy + b
            pts.append((x, y))
        elif up == "H":
            x = ox + take(1)[0]
            pts.append((x, y))
        elif up == "V":
            y = oy + take(1)[0]
            pts.append((x, y))
        elif up in "CSQ":
            v = take({"C": 6, "S": 4, "Q": 4}[up])
            q = [(ox + v[k], oy + v[k + 1]) for k in range(0, len(v), 2)]
            if up == "S":
                first = (2 * x - control[0], 2 * y - control[1]) if previous in ("C", "S") else (x, y)
                q = [first] + q
            pts.extend(_curve([(x, y)] + q, tol))
            control = q[-2]
            x, y = q[-1]
        else:
            raise ValueError(f"Unsupported path command {command}")
        previous = up
    if len(pts) > 1:
        subpaths.append((pts, False))
    return subpaths


def ellipse_points(cx, cy, rx, ry, tol):
    n = max(24, math.ceil(math.pi / math.acos(max(0.0, 1 - tol / max(rx, ry)))))
    n = 4 * math.ceil(n / 4)
    return [(cx + rx * math.cos(2 * math.pi * k / n), cy + ry * math.sin(2 * math.pi * k / n)) for k in range(n)]


def quad_segs(radius, tol):
    return max(4, math.ceil(math.pi / 4 / math.acos(max(0.0, 1 - min(tol / radius, 0.5)))))


def polygons(geometry):
    if geometry.is_empty:
        return EMPTY
    parts = [g for g in shapely.get_parts(geometry, return_index=False) if g.geom_type == "Polygon" and g.area > 0]
    return MultiPolygon(parts)


def nonzero_fill(subpaths):
    """SVG default fill rule. Contours here never nest with opposite winding."""
    signs, shapes = set(), []
    for pts, _ in subpaths:
        if len(pts) < 3:
            continue
        ring = Polygon(pts)
        if not ring.is_valid:
            ring = shapely.make_valid(ring)
        shapes.append(ring)
        signs.add(LinearRing(pts).is_ccw)
    if len(signs) > 1:
        for i, a in enumerate(shapes):
            for b in shapes[i + 1:]:
                if a.intersection(b).area > 1e-9:
                    raise ValueError("Overlapping contours with opposite winding need explicit handling")
    return polygons(unary_union(shapes)) if shapes else EMPTY


@dataclass
class StrokeFloor:
    """Raises gold strokes that would print narrower than `minimum` artwork units."""
    minimum: float = 0.0
    events: list = field(default_factory=list)

    def width(self, colour, width, where):
        if colour == GOLD and 0 < width < self.minimum:
            self.events.append({"at": [round(v, 2) for v in where], "fromUnits": round(width, 4),
                                "toUnits": round(self.minimum, 4)})
            return self.minimum
        return width


RAY = re.compile(r"^M-4 -([\d.]+) L0 -([\d.]+) L4 -\1 Z$")


class Resolver:
    def __init__(self, root, floor=None):
        self.root = root
        self.floor = floor or StrokeFloor()
        self.white, self.gold = EMPTY, EMPTY
        self.ids = {e.get("id"): e for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
        self.rays = []

    def shapes(self, element, matrix, style):
        """Yield (colour, geometry) for fill then stroke, in root coordinates."""
        tag = etree.QName(element).localname
        scale = math.sqrt(abs(matrix[0] * matrix[3] - matrix[1] * matrix[2]))
        tol = FLAT / scale
        get = lambda k, default=0.0: float(element.get(k, default))
        if tag == "path":
            subpaths = parse_path(element.get("d"), tol)
        elif tag == "circle":
            subpaths = [(ellipse_points(get("cx"), get("cy"), get("r"), get("r"), tol), True)]
        elif tag == "ellipse":
            subpaths = [(ellipse_points(get("cx"), get("cy"), get("rx"), get("ry"), tol), True)]
        elif tag == "rect":
            x, y, w, h = get("x"), get("y"), get("width"), get("height")
            r = get("rx")
            if r:
                corner = box(x + r, y + r, x + w - r, y + h - r).buffer(r, quad_segs=quad_segs(r, tol))
                subpaths = [(list(corner.exterior.coords)[:-1], True)]
            else:
                subpaths = [([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True)]
        else:
            raise ValueError(f"Unsupported element <{tag}>")
        put = lambda g: polygons(affine_transform(g, [matrix[0], matrix[2], matrix[1], matrix[3], matrix[4], matrix[5]]))
        fill = style.get("fill", "#000000")
        if fill != "none":
            yield fill, put(nonzero_fill(subpaths))
        stroke, width = style.get("stroke", "none"), float(style.get("stroke-width", 1))
        if width < 0:
            raise ValueError("Negative stroke-width")
        ray = RAY.match(element.get("d", "")) if fill == GOLD and self.floor.minimum else None
        if ray:
            # A tapering ray keeps its full length with a constant-width core.
            half = self.floor.minimum / similarity_scale(matrix) / 2
            base, tip = float(ray[1]), float(ray[2])
            core = LineString([(0, -base - half), (0, -tip + half)]).buffer(half, quad_segs=16)
            self.rays.append([round(matrix[4], 2), round(matrix[5], 2)])
            yield GOLD, put(core)
        if stroke != "none" and width > 0:
            k = similarity_scale(matrix)
            where = affine_transform(Point(subpaths[0][0][0]),
                                     [matrix[0], matrix[2], matrix[1], matrix[3], matrix[4], matrix[5]]).coords[0]
            half = self.floor.width(stroke, width * k, where) / k / 2
            cap = {"butt": "flat", "round": "round", "square": "square"}[style.get("stroke-linecap", "butt")]
            join = {"miter": "mitre", "round": "round", "bevel": "bevel"}[style.get("stroke-linejoin", "miter")]
            segs = quad_segs(half, tol)
            parts = []
            for pts, closed in subpaths:
                line = LinearRing(pts) if closed else LineString(pts)
                parts.append(line.buffer(half, quad_segs=segs, cap_style=cap, join_style=join, mitre_limit=4))
            yield stroke, put(unary_union(parts))

    def reference(self, value):
        return self.ids[re.fullmatch(r"url\(#(.+)\)", value)[1]]

    def clip_region(self, value, matrix):
        shapes = []
        for child in self.reference(value):
            for colour, geometry in self.shapes(child, multiply(matrix, parse_transform(child.get("transform", ""))),
                                                {"fill": child.get("fill", "#000")}):
                shapes.append(geometry)
        return polygons(unary_union(shapes))

    def mask_region(self, value, matrix):
        """Masks in this artwork are strictly white (show) and #000 (hide)."""
        shown = EMPTY

        def paint(colour, geometry):
            nonlocal shown
            if colour == "white":
                shown = polygons(shown.union(geometry))
            elif colour == "#000":
                shown = polygons(shown.difference(geometry))
            else:
                raise ValueError(f"Unexpected mask colour {colour}")

        self.walk(self.reference(value), matrix, {}, None, paint, root=True)
        return shown

    def paint(self, colour, geometry):
        if geometry.is_empty:
            return
        if colour not in (BLACK, WHITE, GOLD):
            raise ValueError(f"Unexpected colour {colour}")
        self.white = polygons(self.white.difference(geometry) if colour != WHITE else self.white.union(geometry))
        self.gold = polygons(self.gold.difference(geometry) if colour != GOLD else self.gold.union(geometry))

    def walk(self, element, matrix, style, region, paint, root=False):
        if not isinstance(element.tag, str):
            return
        tag = etree.QName(element).localname
        if tag == "defs" or (tag in ("mask", "clipPath") and not root):
            return
        unknown = set(element.attrib) - KNOWN_ATTRS
        if unknown:
            raise ValueError(f"Unsupported attributes on <{tag}>: {sorted(unknown)}")
        style = {**style, **{k: element.get(k) for k in
                             ("fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin") if element.get(k)}}
        matrix = multiply(matrix, parse_transform(element.get("transform", "")))
        for attribute, resolve in (("clip-path", self.clip_region), ("mask", self.mask_region)):
            if element.get(attribute):
                extra = resolve(element.get(attribute), matrix)
                region = extra if region is None else polygons(region.intersection(extra))
        if tag in ("svg", "g", "mask"):
            for child in element:
                self.walk(child, matrix, style, region, paint)
            return
        for colour, geometry in self.shapes(element, matrix, style):
            paint(colour, geometry if region is None else polygons(geometry.intersection(region)))

    def resolve(self):
        self.walk(self.root, IDENTITY, {}, None, self.paint)
        return self.white, self.gold


def resolve_svg(source, minimum_gold=0.0):
    root = etree.fromstring(source if isinstance(source, bytes) else source.encode())
    resolver = Resolver(root, StrokeFloor(minimum_gold))
    white, gold = resolver.resolve()
    return white, gold, resolver
