#!/usr/bin/env python3
"""Fast check without KiCad: every item has a current model. Standard library only."""
from __future__ import annotations

import json
import sys

from inventory import CONFIG, MANIFEST, OUTPUT, ROOT, appearance, digest, exclusion, items, model_paths, native_boards, stage_path

LIMIT = 25_000_000
REGENERATE = "bash scripts/panel-models/run.sh"


def problems(manifest: dict) -> list[str]:
    found = []
    recorded = {entry["id"]: entry for entry in manifest["items"]}
    expected = {item["id"]: item for item in items()}
    found += [f"{name}: no model" for name in sorted(expected.keys() - recorded.keys())]
    found += [f"{name}: the panel is gone but its model is still listed" for name in sorted(recorded.keys() - expected.keys())]
    listed = {"manifest.json"}
    for name in sorted(expected.keys() & recorded.keys()):
        item, entry = expected[name], recorded[name]
        if entry["title"] != item["title"] or entry.get("family") != item["family"]:
            found.append(f"{name}: title or family changed")
        sources = item.get("boards") or [item["source"]]
        if [(m["source"], m["model"]) for m in entry["models"]] != list(zip(sources, model_paths(item))):
            found.append(f"{name}: its native files or their order changed")
            continue
        for model in entry["models"]:
            if digest(ROOT / model["source"]) != model["sourceSha256"]:
                found.append(f"{name}: {model['source']} changed after the model was made")
            elif item["kind"] != "printable" and appearance(model["source"]) != model["appearance"]:
                found.append(f"{name}: recorded colours of {model['source']} changed")
        files = [(m["model"], m["sha256"]) for m in entry["models"]] + [(stage_path(item), entry["stageSha256"])]
        total = 0
        for path, sha in files:
            listed.add(path)
            if not (OUTPUT / path).is_file():
                found.append(f"{name}: {path} is missing")
                continue
            size = (OUTPUT / path).stat().st_size
            total += size
            if digest(OUTPUT / path) != sha:
                found.append(f"{name}: {path} differs from the manifest")
            if size > LIMIT:
                found.append(f"{name}: {path} is {size} bytes, over the 25 MB limit")
        if total != entry["bytes"]:
            found.append(f"{name}: recorded size is wrong")
    if manifest["totalBytes"] != sum(e["bytes"] for e in manifest["items"]):
        found.append("manifest: total size is wrong")
    if manifest["excluded"] != [{"source": b, "reason": exclusion(b)} for b in native_boards() if exclusion(b)] or manifest["notModelled"] != CONFIG["notModelled"]:
        found.append("manifest: exclusions changed")
    actual = {str(p.relative_to(OUTPUT)) for p in OUTPUT.rglob("*") if p.is_file()}
    found += [f"{path}: not in the manifest" for path in sorted(actual - listed)]
    allowlist = ROOT / "circuit/publication/assets.json"
    if allowlist.exists():
        prefix = "assets/models/panels/"
        allowed = {a["path"][len(prefix):] for a in json.loads(allowlist.read_text())["assets"] if a["path"].startswith(prefix)}
        if allowed != listed:
            found.append(f"circuit/publication/assets.json: {len(listed - allowed)} models not listed, {len(allowed - listed)} stale; run python3 scripts/panel-models/publish.py")
    return found


if __name__ == "__main__":
    manifest = json.loads(MANIFEST.read_text())
    found = problems(manifest)
    if found:
        sys.exit("\n".join([*found, f"Regenerate with: {REGENERATE}"]))
    print(f"Panel models current: {len(manifest['items'])} items, {sum(len(e['models']) for e in manifest['items'])} models, "
          f"{len(manifest['excluded'])} boards excluded, {manifest['totalBytes'] / 1e6:.1f} MB")
