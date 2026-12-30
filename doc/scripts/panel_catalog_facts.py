"""Facts and markup for the panel catalog. Standard library only.

Every value comes from a native board, the model manifest or doc/data/panel-records.json,
which names the evidence for orders and finishes that no board records.
"""
from __future__ import annotations

import fnmatch
import html
import json
import math
import re
import sys
from collections import Counter
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "doc"
sys.path.append(str(ROOT / "scripts/panel-models"))
from inventory import balanced  # noqa: E402  (scripts/panel-models)

MODELS = "/assets/models/panels/"
BLOB = "https://github.com/Takazudo/zudo-blanks/blob/main/"
TREE = "https://github.com/Takazudo/zudo-blanks/tree/main/"
NOT_RECORDED = "Not recorded"
TYPES = {"plain": "Plain blank", "adapter": "Adapter", "frame": "Side frame or pad", "saucer": "Saucer artwork",
         "art": "Single-board artwork", "layered": "Layered artwork", "printable": "Printable accessory"}
FORMAT_HEIGHTS = {"3U": 128.5}
HP_MM = 5.08


def manifest() -> dict:
    return json.loads((SITE / "public/assets/models/panels/manifest.json").read_text())


def records_data() -> dict:
    return json.loads((SITE / "data/panel-records.json").read_text())


def number(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def join(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" + ("" if count == 1 else "s")


def natural(text: str) -> list:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", text)]


@cache
def board_text(path: str) -> str:
    return (ROOT / path).read_text()


@cache
def board_drills(path: str) -> tuple:
    """(x, y, width, height, plated) of every drilled pad, in board coordinates."""
    def values(block: str, key: str) -> list[float]:
        found = re.search(rf"\({key} ([-\d. e]+)\)", block)
        return [float(v) for v in found.group(1).split()]

    text, drills = board_text(path), []
    for match in re.finditer(r"\((?:footprint|module)\s", text):
        block = balanced(text, match.start())
        at = values(block, "at")
        turn = math.radians(at[2] if len(at) > 2 else 0)
        for pad in re.finditer(r'\(pad (?:"[^"]*"|\S+) (\w+)', block):
            body = balanced(block, pad.start())
            drill = re.search(r"\(drill (?:oval )?([\d.]+)(?: ([\d.]+))?", body)
            if not drill:
                continue
            place = values(body, "at")
            width, height = float(drill[1]), float(drill[2] or drill[1])
            angle = math.radians(place[2] if len(place) > 2 else 0)
            if width != height and abs(math.sin(2 * angle)) > 1e-6:
                raise ValueError(f"{path}: slot at an odd angle")
            if abs(math.sin(angle)) > 0.5:
                width, height = height, width
            drills.append((at[0] + place[0] * math.cos(turn) + place[1] * math.sin(turn),
                           at[1] - place[0] * math.sin(turn) + place[1] * math.cos(turn), width, height, pad[1] == "thru_hole"))
    return tuple(drills)


def drill_groups(model: dict) -> dict:
    """Drilled holes by size and plating, with centres from the front top left corner."""
    drills = board_drills(model["source"])
    # A model of an aluminum panel shows no plating, whatever the pad type says.
    plated_agrees = model["appearance"]["base"]["name"] == "aluminium" or sum(d[4] for d in drills) == model["platedHoles"]
    if len(drills) != model["drills"] or not plated_agrees:
        raise ValueError(f"{model['source']}: drilled holes differ from the model manifest")
    left, top = (model["centreMm"][axis] - model["dimensionsMm"][axis] / 2 for axis in (0, 1))
    groups: dict = {}
    for x, y, width, height, plated in sorted(drills, key=lambda d: (round(d[1], 1), d[0])):
        groups.setdefault((round(width, 3), round(height, 3), plated), []).append((x - left, y - top))
    return groups


def holes(model: dict, positions: bool) -> str:
    parts = []
    for (width, height, plated), centres in drill_groups(model).items():
        shape = plural(len(centres), "round hole") + f" {number(width)} mm" if width == height else \
            plural(len(centres), "slot") + f" {number(width)} × {number(height)} mm"
        text = f"{shape}, {'plated' if plated else 'not plated'}"
        if positions:
            text += ", centered at " + join([f"({number(x)}, {number(y)})" for x, y in centres])
        parts.append(text)
    text = "; ".join(parts) or "No drilled holes"
    if positions and parts:
        text += " mm from the front top left corner"
        if model["appearance"]["base"]["name"] == "aluminium" and any(group[2] for group in drill_groups(model)):
            text += ". “Plated” is the pad type in the board file; the model of an aluminum panel shows none"
    return text


def openings(model: dict) -> int:
    return model["openings"] - model["drills"]


def thickness(path: str) -> str:
    return number(float(re.search(r"\(thickness ([\d.]+)\)", board_text(path))[1]))


def color(model: dict) -> str:
    mask = model["appearance"]["mask"]
    return NOT_RECORDED if mask["illustrative"] else mask["name"].capitalize()


def base(model: dict) -> str:
    material = model["appearance"]["base"]
    return NOT_RECORDED if material["illustrative"] else {"fr4": "FR-4", "aluminium": "Aluminum"}[material["name"]]


def finish(model: dict) -> str:
    if recorded := re.search(r'\(copper_finish "([^"]+)"\)', board_text(model["source"])):
        # KiCad writes "None" when nobody chose a finish.
        if recorded[1] != "None":
            return "No exposed copper" if recorded[1].startswith("No exposed copper") else recorded[1]
    for entry in records_data()["finishes"]:
        if fnmatch.fnmatchcase(model["source"], entry["board"]):
            return entry["text"]
    return NOT_RECORDED


def order(item: dict) -> str:
    found = []
    for entry in records_data()["orders"]:
        if any(fnmatch.fnmatchcase(item["id"], pattern) for pattern in entry["items"]):
            evidence = entry["evidence"].format(item=item["id"])
            if not (ROOT / evidence).exists():
                raise ValueError(f"doc/data/panel-records.json: order evidence is missing: {evidence}")
            links = f"[Evidence]({BLOB}{evidence})" + (f" · [Order record]({entry['page']})" if "page" in entry else "")
            found.append(f"{entry['text']} {links}")
    return " ".join(found) or "No order recorded"


def item_type(item: dict) -> str:
    if item["kind"] in ("layered", "printable"):
        return item["kind"]
    slug = item["family"].removeprefix("panels/")
    for prefix, name in (("plain-", "plain"), ("adapter", "adapter"), ("frames-pads", "frame"), ("saucer/", "saucer"), ("art/", "art")):
        if slug.startswith(prefix):
            return name
    raise ValueError(f"{item['id']}: no catalog type for family {slug}")


def formats(item: dict) -> list[str]:
    if item["kind"] == "printable":
        return []
    named = re.findall(r"(?<![a-z\d])(\d+u)(?![a-z\d])", item["id"].lower())
    if named:
        return [name.upper() for name in named]
    height = item["models"][0]["dimensionsMm"][1]
    return [name for name, value in FORMAT_HEIGHTS.items() if abs(height - value) < 0.1]


def hp(item: dict) -> int | None:
    """Nominal width: the project name first, then the measured width of a front board."""
    if item["kind"] == "printable" or item_type(item) in ("adapter", "frame"):
        return None
    # Panels are made slightly narrower than their nominal width.
    measured = round((item["models"][0]["dimensionsMm"][0] + 0.3) / HP_MM)
    named = re.search(r"-(\d+)hp(?:-|$)", item["id"])
    if named and int(named[1]) != measured:
        raise ValueError(f"{item['id']}: the name says {named[1]}HP but the board measures {measured}HP")
    return measured


def format_text(item: dict) -> str:
    found = formats(item)
    return " to ".join(found) if found else "No rack format"


def summary(item: dict) -> str:
    width = hp(item)
    parts = ([format_text(item)] if formats(item) else []) + ([f"{width}HP"] if width else [])
    return " · ".join([*parts, TYPES[item_type(item)], plural(len(item["models"]), "board" if item["kind"] != "printable" else "part")])


def picture(item: dict, records: list[dict]) -> str:
    own = records_data()["pictures"].get(item["id"])
    return own or next(r["preview"] for r in records if r["directory"] == item["id"])


def page_url(item: dict) -> str:
    return f"/docs/{item['family']}/#{item['id']}" if item["family"] else records_data()["pages"][item["id"]]


def items() -> list[dict]:
    order_of = {"panels/" + f["slug"]: n for n, f in enumerate(json.loads((SITE / "data/panel-pages.json").read_text()))}
    found = [{**item, "family": item.get("family")} for item in manifest()["items"]]
    return sorted(found, key=lambda i: (order_of.get(i["family"], len(order_of)), natural(i["id"])))


def size(model: dict) -> str:
    return f"{number(model['dimensionsMm'][0])} × {number(model['dimensionsMm'][1])} mm"


def stage(item: dict, name: str, height: str = "30rem") -> str:
    title = html.escape(item["title"], quote=True)
    return f'<ModelStage src="{MODELS}{item["stage"]}" id="{name}" title="{title}" load="click" height="{height}" />'


def megabytes(count: int) -> str:
    return f"{count / 1e6:.1f} MB" if count >= 100_000 else f"{max(1, round(count / 1e3))} KB"


def fact_table(rows: list[tuple[str, str]]) -> list[str]:
    return ["| Fact | Value |", "| --- | --- |", *(f"| {name} | {value} |" for name, value in rows), ""]


def item_section(item: dict, record: dict, records: list[dict], preview: list[str] | None = None) -> list[str]:
    """`preview` replaces the single picture, for boards shown from both faces."""
    front, layered = item["models"][0], item["kind"] == "layered"
    width = hp(item)
    roles = {board["path"]: board["role"] for board in record["boards"]}
    lines = [f'<h3 id="{item["id"]}">{html.escape(item["title"])}</h3>', "",
             *(preview or [f'<img class="design-preview" src="/{picture(item, records)}" alt="{"3D model of" if item["id"] in records_data()["pictures"] else "Native KiCad preview of"} {item["id"]}" loading="lazy" />']), "",
             stage(item, f"3d-{item['id']}"), ""]
    rows = [("Format", format_text(item) + (f", {width}HP" if width else "")),
            ("Front board" if layered else "Measured size", size(front)),
            ("Board thickness", " or ".join(sorted({thickness(m["source"]) for m in item["models"]})) + " mm, set in the native board"),
            ("Drilled holes", holes(front, True) + (" (front board)" if layered else "")),
            ("Other openings", (plural(openings(front), "routed opening") if openings(front) else "None") + (" (front board)" if layered else ""))]
    if layered:
        height = len(item["models"]) * item["models"][0]["dimensionsMm"][2] + (len(item["models"]) - 1) * item["gapMm"]
        rows.append(("Stack", f"{plural(len(item['models']), 'board')} with {number(item['gapMm'])} mm gaps, {number(height)} mm nominal without fasteners"))
        rows.append(("Color and finish", "See the board table"))
        rows.append(("Base material", join(sorted({base(m) for m in item["models"]}))))
    else:
        faces = [side for side in ("front", "back") if front["artwork"][side]]
        rows += [("Boards", "1"), ("Drawn copper, mask or silkscreen", join(faces).capitalize() if faces else "None"),
                 ("Color", color(front)), ("Copper finish", finish(front)), ("Base material", base(front))]
    rows += [("Order history", order(item)),
             ("Source", f"[{item['directory']}]({TREE}{item['directory']})"),
             ("3D model", f"{megabytes(item['bytes'])}, made from the native {'boards' if layered else 'board'}")]
    lines += fact_table(rows)
    if layered:
        lines += ["| Board | Native file | Size | Color | Finish | Drilled holes | Other openings | Role |", "| ---: | --- | --- | --- | --- | --- | ---: | --- |"]
        for index, model in enumerate(item["models"], 1):
            lines.append(f"| {index} | [{Path(model['source']).name}]({BLOB}{model['source']}) | {size(model)} | {color(model)} | {finish(model)} | {holes(model, False)} | {openings(model)} | {roles[model['source']]} |")
    else:
        lines += ["| Native file | Role |", "| --- | --- |", f"| [{Path(front['source']).name}]({BLOB}{front['source']}) | {roles[front['source']]} |"]
    return [*lines, ""]


def other_files(record: dict, used: set[str]) -> list[str]:
    """Native files that belong to no catalog item, with the reason they have no model."""
    reasons = {e["source"]: e["reason"] for e in manifest()["excluded"]}
    rest = [board for board in record["boards"] if board["path"] not in used]
    if not rest:
        return []
    return [f'<h3 id="{record["directory"]}-other-files">Other native files</h3>', "",
            "| Native file | Role | Why it is not a catalog item |", "| --- | --- | --- |",
            *(f"| [{Path(b['path']).name}]({BLOB}{b['path']}) | {b['role']} | {reasons[b['path']]} |" for b in rest), ""]


def catalog_grid(records: list[dict]) -> list[str]:
    everything = items()
    def options(name: str, label: str, first: str, values: list[tuple[str, str]]) -> str:
        choices = "".join(f'<option value="{value}">{text}</option>' for value, text in [("", first), *values])
        return f'<label for="catalog-{name}"><span>{label}</span><select id="catalog-{name}">{choices}</select></label>'
    values = filter_values(everything)
    controls = [options("format", "Format", "All formats", [(v.lower(), v) for v in values["format"]]),
                options("hp", "Width", "All widths", [(str(v), f"{v}HP") for v in values["hp"]]),
                options("type", "Type", "All types", [(v, TYPES[v]) for v in values["type"]]),
                '<button type="reset">Show all</button>']
    # Also one line: separate lines would each be wrapped in a paragraph.
    lines = ['<div class="panel-catalog">', f'<form class="catalog-filter" aria-label="Narrow the catalog">{"".join(controls)}</form>', '<div class="catalog-items">']
    for item in everything:
        url, title = page_url(item), html.escape(item["title"])
        tokens = " ".join(f.lower() for f in formats(item))
        lines += [f'<article class="catalog-item" data-item="{item["id"]}" data-format="{tokens}" data-hp="{hp(item) or ""}" data-type="{item_type(item)}">',
                  f'<img src="/{picture(item, records)}" alt="" loading="lazy" />',
                  f'<h3><a href="{url}">{title}</a></h3>', f"<p>{summary(item)}</p>", "</article>"]
    return [*lines, "</div>", f'<p class="catalog-count">of {len(everything)} items shown</p>', "</div>"]


def filter_values(everything: list[dict]) -> dict:
    types = {item_type(i) for i in everything}
    return {"format": sorted({f for i in everything for f in formats(i)}, key=natural),
            "hp": sorted({hp(i) for i in everything} - {None}), "type": [t for t in TYPES if t in types]}


def filter_css() -> str:
    """The filter is plain CSS, so it also works without JavaScript."""
    rules = [f'.panel-catalog:has(#catalog-{name} option[value="{str(value).lower()}"]:checked) .catalog-item:not([data-{name}~="{str(value).lower()}"])'
             for name, values in filter_values(items()).items() for value in values]
    return "/* Generated by doc/scripts/generate_panel_catalog.py. Do not edit. */\n" + ",\n".join(rules) + " {\n  display: none;\n}\n"


def family_table(families: list[dict]) -> list[str]:
    counts = Counter(i["family"] for i in items())
    return ["| Family | Items |", "| --- | ---: |",
            *(f"| [{f['title']}](/docs/panels/{f['slug']}/) | {counts['panels/' + f['slug']]} |" for f in families)]


def models_table() -> list[str]:
    data = manifest()
    lines = [f"{len(data['items'])} items have a 3D model, made of {sum(len(i['models']) for i in data['items'])} files and {megabytes(data['totalBytes'])} in total. Item names lead to the 3D view and the facts.", "",
             "| Item | Type | Front size | Model files | Download size |", "| --- | --- | --- | --- | ---: |"]
    for item in items():
        files = " ".join(f"[{'GLB' if len(item['models']) == 1 else Path(m['model']).stem}]({MODELS}{m['model']})" for m in item["models"])
        lines.append(f"| [{item['title']}]({page_url(item)}) | {TYPES[item_type(item)]} | {size(item['models'][0])} | {files} | {megabytes(item['bytes'])} |")
    reasons = Counter(e["reason"] for e in data["excluded"])
    lines += ["", '<h3 id="not-modelled">Not modelled</h3>', "", *(f"- {plural(count, 'native file')}: {reason}" for reason, count in reasons.items()),
              *(f"- {entry['subject']}: {entry['reason']}" for entry in data["notModelled"])]
    return lines


def spacer_stage() -> str:
    return stage(next(i for i in items() if i["kind"] == "printable"), "3d-blank-module-spacer-m3", "24rem")
