"""Read exported Gerber and Excellon files into Shapely, independently of KiCad."""
from __future__ import annotations

import re
import warnings
from pathlib import Path

import shapely
from gerbonara.rs274x import GerberFile
from gerbonara.utils import MM
from shapely.geometry import LineString, Polygon
from shapely.ops import linemerge, unary_union

from svg_regions import EMPTY, polygons


def _outline(primitive):
    points = primitive.to_arc_poly().approximate_arcs(max_error=0.0005).outline
    shape = Polygon(points)
    return shape if shape.is_valid else shapely.make_valid(shape)


def read_gerber(path):
    """Return (geometry, object count). Y grows downwards, as in KiCad."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        gerber = GerberFile.open(path)
    runs, dark = [], True
    for obj in gerber.objects:
        if not runs or obj.polarity_dark != dark:
            dark = obj.polarity_dark
            runs.append((dark, []))
        runs[-1][1].extend(_outline(p) for p in obj.to_primitives(MM))
    result = EMPTY
    for is_dark, shapes in runs:
        merged = unary_union(shapes)
        result = result.union(merged) if is_dark else result.difference(merged)
    flipped = shapely.transform(result, lambda c: c * [1, -1])
    return polygons(flipped), len(gerber.objects)


def read_outline(path):
    """Edge.Cuts centre lines, merged. Only straight draws are accepted."""
    text = Path(path).read_text()
    scale = 10 ** int(re.search(r"%FSLAX\d(\d)Y\d\d\*%", text)[1])
    if "%MOMM*%" not in text:
        raise ValueError("Outline is not metric")
    lines, position = [], None
    for x, y, op in re.findall(r"X(-?\d+)Y(-?\d+)D0([123])\*", text):
        point = (int(x) / scale, -int(y) / scale)
        if op == "1":
            lines.append(LineString([position, point]))
        elif op == "3":
            raise ValueError("Unexpected flash on Edge.Cuts")
        position = point
    if re.search(r"G0?[23]\*?X", text):
        raise ValueError("Unexpected arc on Edge.Cuts")
    return linemerge(lines) if len(lines) > 1 else lines[0]


def drill_records(path):
    return [line.strip() for line in Path(path).read_text().splitlines()
            if line.strip() and not line.startswith(";")]


def read_drill(path):
    """Return routed slots [(tool mm, start, end)] and round hits [(tool mm, point)]."""
    tools, slots, hits = {}, [], []
    tool = position = None
    down = False
    header = True
    for line in drill_records(path):
        if header:
            m = re.fullmatch(r"T(\d+)C([\d.]+)", line)
            if m:
                tools[m[1]] = float(m[2])
            elif line == "%":
                header = False
            elif line not in ("M48", "FMAT,2", "METRIC"):
                raise ValueError(f"Unexpected drill header: {line}")
            continue
        xy = re.fullmatch(r"(G00|G01)?X(-?[\d.]+)Y(-?[\d.]+)", line)
        if xy:
            point = (float(xy[2]), -float(xy[3]))
            if xy[1] == "G01":
                if not down:
                    raise ValueError("Route while the tool is up")
                slots.append((tools[tool], position, point))
            elif xy[1] is None:
                hits.append((tools[tool], point))
            position = point
        elif re.fullmatch(r"T\d+", line):
            tool = line[1:]
        elif line == "M15":
            down = True
        elif line == "M16":
            down = False
        elif line not in ("G90", "G05", "T0", "M30"):
            raise ValueError(f"Unexpected drill record: {line}")
    return slots, hits
