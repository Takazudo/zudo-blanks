#!/usr/bin/env python3
"""Refresh metadata without native tools; --images explicitly regenerates previews."""

from __future__ import annotations

import argparse
import json
import re
import struct
import subprocess
import tempfile
from pathlib import Path

import fnmatch
import hashlib

import panel_catalog_facts as facts

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "doc"
PANELS = ROOT / "panels"
PREVIEWS = SITE / "public/assets/panels"
GITHUB = "https://github.com/Takazudo/zudo-blanks/tree/main/panels/"
STACKS = {"art-spider-nest", "art-coral-vault", "art-fault-line", "art-kumiko-void", "art-woven-maze"}
SPECIAL = {"art-grouped-lowers", "art-strip-mine"}
COLOR = {
    "black": "#242833", "white": "#e8e7e2", "red": "#b84643", "green": "#508267",
    "blue": "#36799a", "purple": "#79639a", "yellow": "#c6a544",
}


def boards_for(directory: Path) -> list[Path]:
    name = directory.name
    if name in STACKS:
        return sorted(directory.glob("*L??*.kicad_pcb"))
    if name == "art-grouped-lowers":
        return sorted(directory.glob("lower-panel-*/*.kicad_pcb"))
    if name == "art-strip-mine":
        return sorted(directory.glob("pcb-*/strip-mine-*.kicad_pcb"))
    return sorted(directory.glob("*.kicad_pcb"))


def board_color(board: Path) -> str:
    match = re.search(r"(?:^|[-_])(black|white|red|green|blue|purple|yellow)(?:[-_.]|$)", board.as_posix())
    return COLOR[match.group(1)] if match else "#576c73"


def render_board(board: Path, kicad: str, height: int = 370) -> Image.Image:
    from PIL import Image
    with tempfile.TemporaryDirectory(prefix="panel-preview-") as temp:
        svg = Path(temp) / "board.svg"
        png = Path(temp) / "board.png"
        subprocess.run([
            kicad, "pcb", "export", "svg", "--mode-single", "--fit-page-to-board",
            "--exclude-drawing-sheet", "--layers", "F.Mask,F.Silkscreen,Edge.Cuts",
            "--output", str(svg), str(board),
        ], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["sips", "-s", "format", "png", "-Z", str(height), str(svg),
                        "--out", str(png)], check=True, stdout=subprocess.DEVNULL)
        artwork = Image.open(png).convert("RGBA")
        # KiCad plots transparent layer geometry. Color is a visual aid, not a CAM proof.
        base = Image.new("RGBA", artwork.size, board_color(board))
        return Image.alpha_composite(base, artwork).convert("RGB")


def panel_preview(name: str, boards: list[Path], kicad: str) -> Image.Image:
    from PIL import Image, ImageDraw
    if name in STACKS or name in SPECIAL:
        columns = 3 if len(boards) < 8 else 4
        cell_w, cell_h, margin = 240, 300, 20
        rows = (len(boards) + columns - 1) // columns
        sheet = Image.new("RGB", (columns * cell_w + margin * 2, rows * cell_h + margin * 2), "#f4f3ef")
        draw = ImageDraw.Draw(sheet)
        for index, board in enumerate(boards):
            image = render_board(board, kicad, 250)
            image.thumbnail((cell_w - 20, 255), Image.Resampling.LANCZOS)
            x = margin + (index % columns) * cell_w + (cell_w - image.width) // 2
            y = margin + (index // columns) * cell_h
            sheet.paste(image, (x, y))
            label = re.search(r"L\d\d", board.stem)
            title = label.group() if label else board.parent.name.replace("lower-panel-", "").replace("pcb-", "")
            draw.text((margin + (index % columns) * cell_w + 8, y + 262), title, fill="#30343b")
        return sheet
    image = render_board(boards[0], kicad)
    canvas = Image.new("RGB", (500, 430), "#f4f3ef")
    image.thumbnail((450, 385), Image.Resampling.LANCZOS)
    canvas.paste(image, ((500 - image.width) // 2, (430 - image.height) // 2))
    return canvas


DOCS = SITE / "src/content/docs"
START = "{/* BEGIN GENERATED INVENTORY */}"
END = "{/* END GENERATED INVENTORY */}"
SPACER_START = "{/* BEGIN GENERATED SPACER VIEW */}"
SPACER_END = "{/* END GENERATED SPACER VIEW */}"


def family_for(name: str, families: list[dict]) -> str:
    if name == "art-grouped-lowers":
        return "manufacturing/grouped-lowers"
    matches = [entry for entry in families if any(fnmatch.fnmatchcase(name, pattern) for pattern in entry["patterns"])]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one family for {name}, got {len(matches)}")
    return "panels/" + matches[0]["slug"]


def is_two_sided(record: dict) -> bool:
    return "backPreview" in record


def png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Not a PNG")
    return struct.unpack(">II", data[16:24])


def board_role(board: Path) -> str:
    parts = board.relative_to(PANELS).parts
    if "alternatives" in parts:
        return "reference alternative"
    if "fixture" in parts or "test" in parts:
        return "test input"
    if parts[0] == "art-grouped-lowers" or (parts[0] == "art-strip-mine" and parts[1].startswith("panel-")):
        return "fabrication sheet"
    if parts[0] in STACKS or parts[0] == "art-strip-mine":
        return "layer source"
    return "panel source"


def native_board_paths(directory: Path) -> list[Path]:
    # KiCad writes gitignored `.history` copies beside native boards. They are not panel sources.
    return sorted(board for board in directory.rglob("*.kicad_pcb") if ".history" not in board.parts)


def inventory() -> list[dict]:
    families = json.loads((SITE / "data/panel-pages.json").read_text())
    records = []
    for directory in sorted(path for path in PANELS.iterdir() if path.is_dir()):
        boards = native_board_paths(directory)
        if not boards:
            raise ValueError(f"No native boards in {directory}")
        name = directory.name
        family = family_for(name, families)
        back = {}
        if any("panels/" + entry["slug"] == family and "back" in entry.get("faces", []) for entry in families):
            if len(boards) != 1:
                raise ValueError(f"A two-sided preview needs exactly one native board: {name}")
            back = {"backPreview": f"assets/panels/{name}-back.png"}
        records.append({"directory": name, "family": family,
                        "preview": f"assets/panels/{name}.png", **back,
                        "boards": [{"path": str(board.relative_to(ROOT)), "role": board_role(board), "sha256": hashlib.sha256(board.read_bytes()).hexdigest()} for board in boards]})
    return records


def preview_markup(record: dict) -> list[str]:
    name = record["directory"]
    if not is_two_sided(record):
        return [f'<img class="design-preview" src="/{record["preview"]}" alt="Native KiCad preview of {name}" loading="lazy" />']
    lines = ['<div class="face-previews">']
    for face, key in (("Front", "preview"), ("Back", "backPreview")):
        width, height = png_size((SITE / "public" / record[key]).read_bytes())
        lines += ["<figure>", f'<img src="/{record[key]}" alt="{face} of {name}, rendered from the native KiCad board" width="{width}" height="{height}" loading="lazy" />',
                  f"<figcaption>{face}</figcaption>", "</figure>"]
    return lines + ["</div>"]


def block(records: list[dict]) -> str:
    """Generated part of one family page."""
    directories = {record["directory"]: record for record in records}
    members = [item for item in facts.items() if item["directory"].removeprefix("panels/") in directories]
    lines = [START, "", "## Variants and native file roles", ""]
    if members:
        lines += ["Sizes, holes and thickness are read from the native boards. “Not recorded” means that neither the board nor its project README states the fact; the 3D model then uses a neutral color. A model is a picture of the design, not evidence of fit or manufacturing readiness.", "",
                  "| Item | Front size | Drilled holes | Boards |", "| --- | --- | --- | ---: |"]
        for item in members:
            front = item["models"][0]
            lines.append(f'| [{item["title"]}](#{item["id"]}) | {facts.size(front)} | {facts.holes(front, False)} | {len(item["models"])} |')
        lines.append("")
        for item in members:
            record = directories[item["directory"].removeprefix("panels/")]
            lines += facts.item_section(item, record, records, preview_markup(record) if is_two_sided(record) else None)
        used = {model["source"] for item in members for model in item["models"]}
        for record in records:
            lines += facts.other_files(record, used)
        return "\n".join(lines + [END])
    # Fabrication sheets are not catalog items, so they keep a plain file list.
    for record in records:
        name = record["directory"]
        lines += [f'<h3 id="{name}">{name}</h3>', "",
                  *preview_markup(record), "",
                  f'[Project directory]({GITHUB}{name})', "", "| Native file | Role |", "| --- | --- |"]
        for board in record["boards"]:
            lines.append(f'| [{Path(board["path"]).name}](https://github.com/Takazudo/zudo-blanks/blob/main/{board["path"]}) | {board["role"]} |')
        lines.append("")
    return "\n".join(lines + [END])


def catalog(records: list[dict]) -> str:
    families = json.loads((SITE / "data/panel-pages.json").read_text())
    return "\n".join([START, "", "## All items", "", *facts.catalog_grid(records), "", "## Families", "",
                      f"{len(records)} panel directories contain {sum(len(r['boards']) for r in records)} native board files. The {len(families)} family pages preserve every width, revision and alternative. Fabrication sheets and test inputs are counted as files, not as items.", "",
                      *facts.family_table(families), "",
                      "[Grouped lower fabrication sheets](/docs/manufacturing/grouped-lowers/) are documented under Manufacturing. Frozen archive copies are outside this inventory.", "", END])


def models_page() -> str:
    return "\n".join([START, "", *facts.models_table(), "", END])


def spacer_view() -> str:
    return "\n".join([SPACER_START, "", facts.spacer_stage(), "", SPACER_END])


def replace_block(source: str, start: str, end: str, content: str, path: Path) -> str:
    if source.count(start) != 1 or source.count(end) != 1:
        raise ValueError(f"Exactly one generated block required: {path}")
    return source[:source.index(start)] + content + source[source.index(end) + len(end):]


def generated_outputs(records: list[dict]) -> dict[Path, str]:
    outputs = {SITE / "data/panel-inventory.json": json.dumps(records, indent=2) + "\n",
               SITE / "src/styles/panel-catalog.generated.css": facts.filter_css()}
    for page in sorted({record["family"] for record in records}):
        path = DOCS / (page + ".mdx")
        outputs[path] = replace_block(path.read_text(), START, END, block([r for r in records if r["family"] == page]), path)
    index, models = DOCS / "panels/index.mdx", DOCS / "models/index.mdx"
    outputs[index] = replace_block(index.read_text(), START, END, catalog(records), index)
    source = replace_block(models.read_text(), START, END, models_page(), models)
    outputs[models] = replace_block(source, SPACER_START, SPACER_END, spacer_view(), models)
    return outputs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check metadata/page drift without writing")
    parser.add_argument("--images", action="store_true", help="Explicitly run native image generation (KiCad and Pillow; Chromium for two-sided families, sips for the others)")
    parser.add_argument("--kicad-cli", default="kicad-cli")
    parser.add_argument("--only", nargs="*", help="Select preview directories; requires --images")
    args = parser.parse_args()
    if args.only is not None and not args.images:
        parser.error("--only requires --images; metadata always covers all directories")
    records = inventory()
    if args.check and args.images:
        parser.error("--check and --images cannot be combined")
    # Images come first: two-sided page markup records their pixel size.
    if args.images:
        selected = set(args.only) if args.only is not None else {r["directory"] for r in records}
        unknown = selected - {r["directory"] for r in records}
        if unknown:
            raise SystemExit(f"Unknown panel directories: {sorted(unknown)}")
        two_sided = {r["directory"]: (SITE / "public" / r["preview"], SITE / "public" / r["backPreview"])
                     for r in records if is_two_sided(r)}
        for name in sorted(selected):
            if name in two_sided:
                from two_sided_preview import render_faces
                front, back = two_sided[name]
                render_faces(boards_for(PANELS / name)[0], args.kicad_cli, front, back)
                continue
            image = panel_preview(name, boards_for(PANELS / name), args.kicad_cli)
            image.save(PREVIEWS / f"{name}.png", optimize=True)
    outputs = generated_outputs(records)
    drift = [str(path.relative_to(ROOT)) for path, content in outputs.items() if not path.exists() or path.read_text() != content]
    if args.check:
        if drift:
            raise SystemExit("Generated output drift: " + ", ".join(drift))
    else:
        for path, content in outputs.items():
            path.write_text(content)
    print(f"Metadata {'checked' if args.check else 'generated'}: {len(records)} directories, {sum(len(r['boards']) for r in records)} native files")


if __name__ == "__main__":
    main()
