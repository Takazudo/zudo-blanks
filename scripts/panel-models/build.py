#!/usr/bin/env python3
"""Turn what KiCad extracted into models, stage definitions and the manifest."""
from __future__ import annotations

import argparse
import io
import json
import math
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image, ImageDraw, ImageFilter
from shapely import STRtree, constrained_delaunay_triangles
from shapely.geometry import Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from glb import Writer
from inventory import CONFIG, GITHUB, MANIFEST, OUTPUT, ROOT, appearance, digest, exclusion, items, model_paths, native_boards, stage_path

TOLERANCE = CONFIG["outlineToleranceMm"]
LEVELS = 5  # Steps per layer that antialiased artwork edges are stored in.
SURFACE = {  # roughness, metalness
    "mask": (0.42, 0.0), "silkscreen": (0.8, 0.0), "copper": (0.36, 0.55),
    "fr4": (0.78, 0.0), "aluminium": (0.4, 0.85), "neutral": (0.78, 0.0),
}


def linear(color: str) -> np.ndarray:
    c = np.array([int(color[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb8(c: np.ndarray) -> np.ndarray:
    return np.rint(255 * np.where(c <= 0.0031308, c * 12.92, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - 0.055)).astype(np.uint8)


# ---------------------------------------------------------------- geometry

def board_polygon(native: dict) -> Polygon:
    """The routed board: outline minus cutouts minus drills, in KiCad coordinates."""
    if len(native["polygons"]) != 1:
        raise ValueError(f"{native['source']}: expected one connected board")
    shape = Polygon(native["polygons"][0]["outer"], native["polygons"][0]["holes"]).simplify(TOLERANCE, preserve_topology=True)
    # Drills keep every point KiCad gives them, so their size stays exact.
    if native["drills"]:
        shape = shape.difference(unary_union([Polygon(d["polygon"]) for d in native["drills"]]))
    if shape.geom_type != "Polygon" or not shape.is_valid:
        raise ValueError(f"{native['source']}: drills split the board or the outline is invalid")
    return shape


def plated_rings(native: dict, shape: Polygon) -> set[int]:
    """Openings that are exactly one plated drill."""
    rings = [Polygon(r) for r in shape.interiors]
    tree, found = STRtree([r.centroid for r in rings]), set()
    for drill in native["drills"]:
        if drill["plated"] and rings:
            hole = Polygon(drill["polygon"])
            nearest = int(tree.nearest(Point(drill["at"])))
            if rings[nearest].centroid.distance(Point(drill["at"])) < 0.05 and abs(rings[nearest].area - hole.area) < 0.02 * hole.area:
                found.add(nearest)
    return found


def walls(rings: list[np.ndarray], half: float):
    """Side walls. Each ring keeps the board on its left. Shallow bends are shaded smooth."""
    positions, normals, triangles, count = [], [], [], 0
    for ring in rings:
        following = np.roll(ring, -1, 0)
        direction = following - ring
        direction /= np.linalg.norm(direction, axis=1, keepdims=True)
        outward = np.stack([direction[:, 1], -direction[:, 0]], 1)
        before = np.roll(outward, 1, 0)
        smooth = (outward * before).sum(1) > math.cos(math.radians(30))
        mean = outward + before
        mean /= np.maximum(np.linalg.norm(mean, axis=1, keepdims=True), 1e-9)
        start = np.where(smooth[:, None], mean, outward)
        end = np.where(np.roll(smooth, -1)[:, None], np.roll(mean, -1, 0), outward)
        n = len(ring)
        corners = np.stack([ring, following, following, ring], 1).reshape(-1, 2)
        depth = np.tile([-half, -half, half, half], n)[:, None]
        positions.append(np.hstack([corners, depth]))
        flat = np.stack([start, end, end, start], 1).reshape(-1, 2)
        normals.append(np.hstack([flat, np.zeros((4 * n, 1))]))
        base = count + 4 * np.arange(n)[:, None]
        triangles.append((base + np.array([[0, 1, 2, 0, 2, 3]])).reshape(-1))
        count += 4 * n
    # Neighbouring quads share a vertex wherever position and normal agree.
    vertex = np.hstack([np.vstack(positions), np.vstack(normals)]).astype("<f4")
    unique, inverse = np.unique(vertex, axis=0, return_inverse=True)
    return unique[:, :3], unique[:, 3:], inverse.reshape(-1)[np.concatenate(triangles)]


# ---------------------------------------------------------------- artwork

def coverage(folder: Path, layer: str, box: tuple[float, float, float, float], size: tuple[int, int]) -> np.ndarray:
    """How much of each pixel KiCad's plot of a layer covers, seen from the front."""
    text = (folder / f"{layer}.svg").read_text()
    # KiCad plots on a page in millimetres. Look at the board's own rectangle of it.
    x0, y0, x1, y1 = box
    text, changed = re.subn(r'width="[\d.]+mm" height="[\d.]+mm" viewBox="[^"]+"',
                            f'width="{size[0]}" height="{size[1]}" viewBox="{x0} {y0} {x1 - x0} {y1 - y0}" preserveAspectRatio="none"', text, count=1)
    if changed != 1:
        raise ValueError(f"{folder}/{layer}.svg: unexpected SVG header")
    image = Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=text)))).convert("RGBA")
    if image.size != size:
        raise ValueError(f"{layer}: rasterized to {image.size}, expected {size}")
    return np.asarray(image)[:, :, 3] / 255


def states(folder: Path, side: str, box, size) -> np.ndarray:
    """One palette index per pixel: LEVELS steps each of copper, mask opening and silkscreen."""
    index = np.zeros((size[1], size[0]), np.uint8)
    for layer in ("Cu", "Mask", "SilkS"):
        step = np.rint(coverage(folder, f"{side}.{layer}", box, size) * (LEVELS - 1)).astype(np.uint8)
        index = index * LEVELS + step
    return index


def palette(look: dict) -> tuple[np.ndarray, np.ndarray]:
    """Colour (linear) and (roughness, metalness) for every state."""
    mask, copper, base, silk = (linear(look[p]["color"]) for p in ("mask", "copper", "base", "silkscreen"))
    # Metal is kept partly matt: the viewer has little to reflect, and pure metal turns dark.
    # Copper under mask shows as a slightly lighter mask. The amount is illustrative.
    covered = mask + (1 - mask) * 0.035
    base_surface = SURFACE[look["base"]["name"]]
    colors, surfaces = [], []
    for state in range(LEVELS ** 3):
        cu, opening, ink = (state // LEVELS ** 2 / (LEVELS - 1), state // LEVELS % LEVELS / (LEVELS - 1), state % LEVELS / (LEVELS - 1))
        parts = [(cu * (1 - opening), covered, SURFACE["mask"]), ((1 - cu) * (1 - opening), mask, SURFACE["mask"]),
                 (cu * opening, copper, SURFACE["copper"]), ((1 - cu) * opening, base, base_surface)]
        color = sum(w * c for w, c, _ in parts)
        surface = sum(w * np.array(s) for w, _, s in parts)
        colors.append(color * (1 - ink) + silk * ink)
        surfaces.append(surface * (1 - ink) + np.array(SURFACE["silkscreen"]) * ink)
    return np.array(colors), np.array(surfaces)


def indexed_png(index: np.ndarray, colors: np.ndarray) -> bytes:
    used, compact = np.unique(index, return_inverse=True)
    image = Image.frombytes("P", (index.shape[1], index.shape[0]), compact.astype(np.uint8).tobytes())
    image.putpalette(colors[used].astype(np.uint8).tobytes())
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True, bits=next(b for b in (1, 2, 4, 8) if len(used) <= 2 ** b))
    return out.getvalue()


def inside(shape: Polygon, box, size) -> np.ndarray:
    """Pixels well inside the board, away from the antialiased rims of its openings."""
    image = Image.new("L", size, 0)
    draw = ImageDraw.Draw(image)
    to_pixel = lambda ring: [((x - box[0]) * size[0] / (box[2] - box[0]), (y - box[1]) * size[1] / (box[3] - box[1])) for x, y in ring.coords]
    draw.polygon(to_pixel(shape.exterior), fill=255)
    for hole in shape.interiors:
        draw.polygon(to_pixel(hole), fill=0)
    return np.asarray(image.filter(ImageFilter.MinFilter(5))) > 0


# ---------------------------------------------------------------- one board

def build_board(job: tuple[str, str, str, str]) -> dict:
    source, model, label, work = job
    folder = Path(work) / source
    native = json.loads((folder / "board.json").read_text())
    if native["sha256"] != digest(ROOT / source):
        raise ValueError(f"{source} changed after extraction; run extraction again")
    if native["thickness"] != CONFIG["boardThicknessMm"]:
        raise ValueError(f"{source}: thickness {native['thickness']} mm needs a decision")
    shape = board_polygon(native)
    box = shape.bounds
    width, height = box[2] - box[0], box[3] - box[1]
    centre = np.array([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2])
    # Narrow panels get the full resolution; a wide one is held to what a phone can keep in memory.
    scale = min(CONFIG["texturePixelsPerMm"], math.sqrt(CONFIG["texturePixels"] / (width * height)))
    size = (round(width * scale), round(height * scale))
    half = native["thickness"] / 2
    look = appearance(source)

    # KiCad's Y points down and glTF's up, so the flip reverses every ring once.
    upright = orient(Polygon([((x - centre[0]), -(y - centre[1])) for x, y in shape.exterior.coords],
                             [[((x - centre[0]), -(y - centre[1])) for x, y in r.coords] for r in shape.interiors]))
    rings = [np.array(r.coords)[:-1] for r in (upright.exterior, *upright.interiors)]
    flat = np.vstack(rings)
    # Constrained Delaunay leaves no seams; ear clipping skips points on straight lines.
    at = {tuple(p): i for i, p in enumerate(flat.tolist())}
    if len(at) != len(flat):
        raise ValueError(f"{source}: openings touch in a point")
    cells = constrained_delaunay_triangles(Polygon(rings[0], rings[1:])).geoms
    face = np.array([[at[p] for p in orient(cell).exterior.coords[:3]] for cell in cells])
    if len(face) != len(flat) + 2 * (len(rings) - 1) - 2 or abs(sum(c.area for c in cells) - upright.area) > 1e-6 * upright.area:
        raise ValueError(f"{source}: triangulation does not cover the board")
    uv = np.stack([flat[:, 0] / width + 0.5, 0.5 - flat[:, 1] / height], 1)

    writer = Writer(label, {"source": source, "sourceSha256": native["sha256"]})
    colors, surfaces = palette(look)
    solid = inside(shape, box, size)
    artwork = {}
    for side, name, sign in (("F", "front", 1), ("B", "back", -1)):
        index = states(folder, side, box, size)
        seen = np.unique(index[solid])
        textured = len(seen) > 1
        if textured:
            packed = np.zeros((len(surfaces), 3))
            packed[:, 1:] = np.rint(surfaces * 255)
            pbr = {"baseColorTexture": {"index": writer.texture(indexed_png(index, srgb8(colors)))}}
            if len(np.unique(packed[seen], axis=0)) > 1:
                pbr["metallicRoughnessTexture"] = {"index": writer.texture(indexed_png(index, packed))}
            else:
                pbr.update(roughnessFactor=round(float(surfaces[seen[0]][0]), 3), metallicFactor=round(float(surfaces[seen[0]][1]), 3))
        else:
            state = int(seen[0])
            pbr = {"baseColorFactor": [*np.round(colors[state], 5).tolist(), 1], "roughnessFactor": round(float(surfaces[state][0]), 3),
                   "metallicFactor": round(float(surfaces[state][1]), 3)}
        # Both faces map native X and Y straight to the plot, which KiCad draws as
        # seen from the front. Looking at the back face from behind mirrors it,
        # once, exactly as on a real board. The pixels are never flipped.
        writer.mesh(f"{label}~{name}", writer.material(f"{name}-artwork" if textured else f"{name}-mask", pbr),
                    np.hstack([flat, np.full((len(flat), 1), half * sign)]), np.tile([0.0, 0.0, sign], (len(flat), 1)),
                    (face if sign > 0 else face[:, ::-1]).reshape(-1), uv if textured else None)
        artwork[name] = textured

    plated = plated_rings(native, shape) if look["base"]["name"] != "aluminium" else set()
    # Interior rings keep their order through the flip.
    base = SURFACE[look["base"]["name"]]
    plain = [r for i, r in enumerate(rings) if i == 0 or i - 1 not in plated]
    writer.mesh(f"{label}~edge", writer.material("board-edge", {
        "baseColorFactor": [*np.round(linear(look["base"]["color"]), 5).tolist(), 1], "roughnessFactor": base[0], "metallicFactor": base[1]}), *walls(plain, half))
    if plated:
        writer.mesh(f"{label}~plating", writer.material("plated-hole", {
            "baseColorFactor": [*np.round(linear(look["copper"]["color"]), 5).tolist(), 1], "roughnessFactor": SURFACE["copper"][0], "metallicFactor": SURFACE["copper"][1]}),
            *walls([rings[i + 1] for i in sorted(plated)], half))
    data = writer.bytes()
    path = OUTPUT / model
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"source": source, "sourceSha256": native["sha256"], "model": model, "bytes": len(data), "sha256": digest(path),
            "dimensionsMm": [round(width, 3), round(height, 3), native["thickness"]], "centreMm": [round(float(v), 4) for v in centre],
            "openings": len(rings) - 1, "drills": len(native["drills"]), "platedHoles": len(plated),
            "artwork": artwork, "appearance": look}


# ---------------------------------------------------------------- printable

def build_printable(item: dict) -> dict:
    """One object of a 3MF project: the first build item and the mesh it points to."""
    space = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
    production = "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}"
    source, model = item["source"], model_paths(item)[0]
    with zipfile.ZipFile(ROOT / source) as archive:
        scene = ET.fromstring(archive.read("3D/3dmodel.model"))
        if scene.get("unit") != "millimeter":
            raise ValueError(f"{source}: unit {scene.get('unit')}")
        copies = scene.findall(f"{space}build/{space}item")
        parts = {o.get("id"): o.findall(f"{space}components/{space}component") for o in scene.iter(f"{space}object")}
        meshes = {(p.get(f"{production}path"), p.get("objectid"), p.get("transform")) for c in copies for p in parts[c.get("objectid")]}
        if len(meshes) != 1 or any(len(parts[c.get("objectid")]) != 1 for c in copies):
            raise ValueError(f"{source}: the plate holds different objects; extend the generator")
        path, objectid, transform = meshes.pop()
        if transform != "1 0 0 0 1 0 0 0 1 0 0 0":
            raise ValueError(f"{source}: transformed component")
        mesh = next(o for o in ET.fromstring(archive.read(path.lstrip("/"))).iter(f"{space}object") if o.get("id") == objectid)
    points = np.array([[float(v.get(k)) for k in "xyz"] for v in mesh.iter(f"{space}vertex")])
    faces = np.array([[int(t.get(k)) for k in ("v1", "v2", "v3")] for t in mesh.iter(f"{space}triangle")])
    points -= (points.min(0) + points.max(0)) / 2
    corners = points[faces]
    flat = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    unit = flat / np.linalg.norm(flat, axis=1, keepdims=True)
    # Smooth over bends below 30 degrees, keep the rims sharp.
    normals = np.repeat(unit[:, None], 3, 1)
    around: dict[int, list[int]] = {}
    for t, triangle in enumerate(faces):
        for v in triangle:
            around.setdefault(int(v), []).append(t)
    for t, triangle in enumerate(faces):
        for k, v in enumerate(triangle):
            near = [o for o in around[int(v)] if unit[o] @ unit[t] > math.cos(math.radians(30))]
            total = flat[near].sum(0)
            normals[t, k] = total / np.linalg.norm(total)
    vertex, inverse = np.unique(np.hstack([corners.reshape(-1, 3), normals.reshape(-1, 3)]).astype("<f4"), axis=0, return_inverse=True)
    color = CONFIG["colors"]["printable"]["neutral"]
    writer = Writer(item["id"], {"source": source, "sourceSha256": digest(ROOT / source)})
    writer.mesh("spacer", writer.material("filament", {"baseColorFactor": [*np.round(linear(color), 5).tolist(), 1], "roughnessFactor": 0.7, "metallicFactor": 0}),
                vertex[:, :3], vertex[:, 3:], inverse.reshape(-1))
    data = writer.bytes()
    (OUTPUT / model).parent.mkdir(parents=True, exist_ok=True)
    (OUTPUT / model).write_bytes(data)
    return {"source": source, "sourceSha256": digest(ROOT / source), "model": model, "bytes": len(data), "sha256": digest(OUTPUT / model),
            "dimensionsMm": [round(float(v), 3) for v in points.max(0) - points.min(0)], "copiesInSource": len(copies),
            "appearance": {"filament": {"name": "neutral", "color": color, "evidence": None, "illustrative": True}}}


# ---------------------------------------------------------------- stage definitions

NAMES = {"gold": "ENIG gold", "hasl": "Lead-free HASL", "fr4": "FR-4", "aluminium": "Aluminium"}


def facts(board: dict) -> list[list[str]]:
    size, look = board["dimensionsMm"], board["appearance"]
    rows = [["Board", " × ".join(f"{v:g}" for v in size) + " mm"], ["Drilled holes and slots", str(board["drills"])]]
    if board["openings"] > board["drills"]:
        rows.append(["Routed openings", str(board["openings"] - board["drills"])])
    for part, label in (("mask", "Solder mask"), ("copper", "Exposed copper"), ("base", "Base material")):
        # Say nothing about gold on a board that shows none.
        if part == "copper" and not any(board["artwork"].values()):
            continue
        entry = look[part]
        rows.append([label, "Not recorded; colour is illustrative" if entry["illustrative"] else NAMES.get(entry["name"], entry["name"].capitalize())])
    return rows


def stage(item: dict, boards: list[dict]) -> dict:
    definition = {"version": 1, "title": item["title"]}
    prefix = f"{item['id']}/"
    faces = [{"id": "front", "label": "Front", "view": "front"}, {"id": "back", "label": "Back", "view": "back"}]
    scenes = [{"id": "assembled", "label": "Assembled", "view": "iso"}, {"id": "exploded", "label": "Exploded", "view": "iso", "explode": 1}, *faces]
    # One solid thing has nothing to pull apart. A single layer with a written
    # distance of zero also keeps the viewer's own Explode control from doing so.
    whole = [0, 0, 0]
    if item["kind"] == "printable":
        return {**definition, "sources": [{"id": "model", "url": boards[0]["model"][len(prefix):]}],
                "layers": [{"id": "spacer", "label": "Spacer", "match": "spacer", "explode": whole}],
                "parts": {"spacer": {"label": item["title"], "facts": [["Size", " × ".join(f"{v:g}" for v in boards[0]["dimensionsMm"]) + " mm"], ["Source", item["note"]],
                                                                       ["Colour", "Not recorded; illustrative"]],
                                     "href": GITHUB + boards[0]["source"], "linkLabel": "Printer project file"}},
                "scenes": [{"id": "assembled", "label": "Spacer", "view": "iso", "dimensions": True}]}
    part = lambda board: {"facts": facts(board), "href": GITHUB + board["source"], "linkLabel": "Native KiCad board"}
    if item["kind"] == "panel":
        return {**definition, "sources": [{"id": "panel", "url": boards[0]["model"][len(prefix):]}],
                "layers": [{"id": "board", "label": "Board", "match": "panel~*", "explode": whole}],
                "partPattern": "^([^~]+)", "parts": {"panel": {"label": item["title"], **part(boards[0])}},
                "scenes": [{"id": "assembled", "label": "Overview", "view": "iso"}, *faces]}
    top = boards[0]["centreMm"]
    pitch = CONFIG["boardThicknessMm"] + item["gapMm"]
    sources, layers, parts = [], [], {}
    for number, board in enumerate(boards):
        name = f"L{number + 1:02d}"
        color = board["appearance"]["mask"]["name"]
        gold = board["appearance"]["copper"]["name"] == "gold" and board["artwork"]["front"]
        label = f"{number + 1}. {color.capitalize()}{' with gold' if gold else ''}"
        # Native boards of a stack share one coordinate frame; Y points down there.
        at = [round(board["centreMm"][0] - top[0], 4) + 0.0, round(top[1] - board["centreMm"][1], 4) + 0.0, round(-number * pitch, 4) + 0.0]
        sources.append({"id": name, "url": board["model"][len(prefix):], "layer": name, "position": at})
        layers.append({"id": name, "label": label, "explode": [0, 0, round(14 * ((len(boards) - 1) / 2 - number), 3)]})
        parts[name] = {"label": label, **part(board)}
    return {**definition, "sources": sources, "layers": layers, "partPattern": "^([^~]+)", "parts": parts, "scenes": scenes}


# ---------------------------------------------------------------- everything

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True, help="Directory that extract.py wrote to")
    parser.add_argument("--only", nargs="*", help="Rebuild these item ids and keep the other manifest entries")
    args = parser.parse_args()
    everything = items()
    chosen = [i for i in everything if args.only is None or i["id"] in args.only]
    if args.only is not None and (unknown := set(args.only) - {i["id"] for i in everything}):
        parser.error(f"unknown items: {sorted(unknown)}")
    kept = {}
    if args.only is not None and MANIFEST.exists():
        kept = {e["id"]: e for e in json.loads(MANIFEST.read_text())["items"]}
    if args.only is None:
        # Everything here is generated, so a removed panel leaves nothing behind.
        shutil.rmtree(OUTPUT, ignore_errors=True)
    jobs = [(source, model, f"L{n + 1:02d}" if i["kind"] == "layered" else "panel", str(args.work))
            for i in chosen if i["kind"] != "printable" for n, (source, model) in enumerate(zip(i["boards"], model_paths(i)))]
    with ProcessPoolExecutor() as pool:
        built = {b["model"]: b for b in pool.map(build_board, jobs)}
    for item in chosen:
        boards = [build_printable(item)] if item["kind"] == "printable" else [built[m] for m in model_paths(item)]
        path = OUTPUT / stage_path(item)
        path.write_text(json.dumps(stage(item, boards), indent=1, ensure_ascii=False) + "\n")
        entry = {k: item[k] for k in ("id", "title", "kind", "role", "directory", "family", "gapMm", "gapSource") if item.get(k) is not None}
        entry.update(stage=stage_path(item), stageSha256=digest(path), bytes=sum(b["bytes"] for b in boards) + path.stat().st_size, models=boards)
        kept[item["id"]] = entry
    records = [kept[i["id"]] for i in everything if i["id"] in kept]
    versions = {json.loads((args.work / b["source"] / "board.json").read_text())["kicad"] for i in chosen if i["kind"] != "printable" for b in kept[i["id"]]["models"]}
    pins = dict(line.split("=", 1) for line in (Path(__file__).parent / "pin.env").read_text().splitlines() if "=" in line)
    if versions - {pins["KICAD_VERSION"]}:
        raise SystemExit(f"Extracted with KiCad {versions}, pinned {pins['KICAD_VERSION']}")
    excluded = [{"source": b, "reason": exclusion(b)} for b in native_boards() if exclusion(b)]
    MANIFEST.write_text(json.dumps({
        "schemaVersion": 1, "generator": "scripts/panel-models", "kicad": pins["KICAD_VERSION"], "kicadImage": pins["KICAD_IMAGE"],
        "texturePixelsPerMm": CONFIG["texturePixelsPerMm"], "texturePixels": CONFIG["texturePixels"], "outlineToleranceMm": TOLERANCE,
        "note": "Models illustrate the native boards. They are not manufacturing data. A colour marked illustrative has no recorded source.",
        "totalBytes": sum(r["bytes"] for r in records), "items": records, "excluded": excluded, "notModelled": CONFIG["notModelled"],
    }, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(chosen)} items, {sum(len(kept[i['id']]['models']) for i in chosen)} models, "
          f"{sum(kept[i['id']]['bytes'] for i in chosen) / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
