#!/usr/bin/env python3
"""Check complete native-file coverage, authored family destinations and metadata drift."""
from __future__ import annotations

import json
from pathlib import Path
from generate_panel_catalog import DOCS, ROOT, SITE, PREVIEWS, generated_outputs, inventory, is_two_sided, native_board_paths, png_size

records = inventory()
expected = generated_outputs(records)
for path, content in expected.items():
    assert path.read_text() == content, f"Generated output drift: {path.relative_to(ROOT)}"
families = json.loads((SITE / "data/panel-pages.json").read_text())
family_pages = {str(path.relative_to(DOCS / "panels").with_suffix("")) for path in (DOCS / "panels").rglob("*.mdx") if path.name != "index.mdx"}
assert {entry["slug"] for entry in families} == family_pages, "Family mapping and authored family pages differ"
assert len({entry["slug"] for entry in families}) == len(families), "Duplicate family slug"
actual_boards = {str(path.relative_to(ROOT)) for path in native_board_paths(ROOT / "panels")}
recorded_boards = [board["path"] for record in records for board in record["boards"]]
assert len(recorded_boards) == len(set(recorded_boards)), "Native files counted twice"
assert set(recorded_boards) == actual_boards, "Recursive board coverage incomplete"
roles = {"panel source", "layer source", "reference alternative", "fabrication sheet", "test input"}
for record in records:
    page = DOCS / (record["family"] + ".mdx")
    text = page.read_text()
    assert f'id="{record["directory"]}"' in text, f"Missing variant anchor: {page}"
    assert f'/{record["preview"]}' in text, f"Missing preview: {page}"
    for board in record["boards"]:
        assert board["role"] in roles, board
        assert board["path"] in text and board["role"] in text, board
    image = SITE / "public" / record["preview"]
    data = image.read_bytes()
    width, height = png_size(data)
    assert width > 100 and height > 100, image
    if is_two_sided(record):
        back = SITE / "public" / record["backPreview"]
        back_data = back.read_bytes()
        assert f'/{record["backPreview"]}' in text, f"Missing back preview: {page}"
        assert png_size(back_data) == (width, height), f"Front and back sizes differ: {back}"
        # The renderer stores the face and board hash as PNG text, so a stale or swapped image fails here without KiCad.
        for face, content in (("front", data), ("back", back_data)):
            assert f'{face} {record["boards"][0]["sha256"]}'.encode() in content, f"Stale {face} preview: {record['directory']}"
expected_images = {Path(record[key]).name for record in records for key in ("preview", "backPreview") if key in record}
assert {path.name for path in PREVIEWS.glob("*.png")} == expected_images, "Preview files and inventory differ"
catalog = (DOCS / "panels/index.mdx").read_text()
assert catalog.count('class="panel-card"') == len(families), "Family cards drifted"
for family in families:
    assert '/docs/panels/' + family['slug'] + '/' in catalog, family
    assert (DOCS / "panels" / (family["slug"] + ".mdx")).is_file(), family
for slug in ("spider-nest", "coral-vault", "fault-line", "kumiko-void", "woven-maze"):
    page = (DOCS / "panels/art" / f"{slug}.mdx").read_text()
    assert f'/viewers/pcb-art/?design={slug}' in page, slug
    assert 'class="viewer-frame"' in page and 'loading="lazy"' in page and 'title="' in page, slug
kumiko = (DOCS / "panels/art/kumiko-void.mdx").read_text()
assert "variant=wide" in kumiko and "variant=standard" in kumiko and "reference only" in kumiko
assert '/viewers/strip-mine/' in (DOCS / "panels/art/strip-mine.mdx").read_text()
# The completed cart is external, pinned, and exact; no entire archive copied into site assets.
completion = json.loads((ROOT / "order-packages/four-art-series/ordered/completion.json").read_text())
order_page = (DOCS / "manufacturing/order.mdx").read_text()
commit = "f31c49d3cad0364033c18d4f91d07139ea4872f5"
for package in completion["packages"]:
    assert f'{commit}/order-packages/four-art-series/ordered/bundle/{package["path"]}' in order_page, package
assert len(completion["packages"]) == 13
migration = json.loads((SITE / "data/route-migration.json").read_text())
assert len(migration["overlay"]) == 28, "Every overlay page needs a disposition"
for item in migration["overlay"]:
    assert item["disposition"], item
print(f"Catalog passed: {len(records)} directories, {len(recorded_boards)} native files, {len(families)} families, 28 overlay dispositions; metadata drift clean")
