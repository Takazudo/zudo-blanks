#!/usr/bin/env python3
"""List the generated models in circuit/publication/assets.json. Other entries stay as they are."""
import json

from inventory import MANIFEST, ROOT, stage_path

PREFIX = "assets/models/panels/"
path = ROOT / "circuit/publication/assets.json"
data = json.loads(path.read_text())
manifest = json.loads(MANIFEST.read_text())
entries = [{"path": PREFIX + "manifest.json", "reason": "Sources, sizes and SHA-256 of our own panel models; holds no component evidence."}]
for item in manifest["items"]:
    entries.append({"path": PREFIX + stage_path(item), "reason": f"3D view definition of our own {item['title']}."})
    for model in item["models"]:
        entries.append({"path": PREFIX + model["model"], "reason": f"3D model of our own {item['title']}, made from {model['source']}; not manufacturing data."})
data["assets"] = sorted([a for a in data["assets"] if not a["path"].startswith(PREFIX)] + entries, key=lambda a: a["path"])
path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
print(f"{len(entries)} model files listed")
