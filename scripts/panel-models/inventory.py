"""Which items exist, from which native files. Standard library only."""
from __future__ import annotations

import fnmatch
import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUTPUT = ROOT / "doc/public/assets/models/panels"
MANIFEST = OUTPUT / "manifest.json"
CONFIG = json.loads((HERE / "config.json").read_text())
GITHUB = "https://github.com/Takazudo/zudo-blanks/blob/main/"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def native_boards(root: Path = ROOT) -> list[str]:
    # KiCad writes gitignored `.history` copies beside native boards.
    return sorted(str(p.relative_to(root)) for p in (root / "panels").rglob("*.kicad_pcb") if ".history" not in p.parts)


def exclusion(path: str) -> str | None:
    return next((e["reason"] for e in CONFIG["exclusions"] if fnmatch.fnmatchcase(path, e["pattern"])), None)


def family(directory: str, root: Path) -> dict:
    families = json.loads((root / "doc/data/panel-pages.json").read_text())
    found = [f for f in families if any(fnmatch.fnmatchcase(directory, p) for p in f["patterns"])]
    if len(found) != 1:
        raise ValueError(f"{directory}: expected one family in doc/data/panel-pages.json, found {len(found)}")
    return found[0]


def single_title(directory: str, title: str, count: int) -> str:
    """Family title plus what tells this panel from its siblings."""
    if count == 1:
        return title
    if frame := re.fullmatch(r"zb-side-(frame|frame-pad)-(\d+)u", directory):
        return f"Side {frame.group(1).replace('-', ' ')}, {frame.group(2)}U"
    if width := re.search(r"-(\d+)hp$", directory):
        return f"{re.sub(r' blanks$', ' blank', title)}, {width.group(1)}HP"
    if version := re.search(r"-v(\d+)$", directory):
        return f"{title} v{version.group(1)}"
    prefix = "art-" + title.lower().replace(" ", "-") + "-"
    if directory.startswith(prefix):
        return f"{title}: {directory[len(prefix):].replace('-', ' ').title()}"
    return title


def items(root: Path = ROOT) -> list[dict]:
    """Every catalog item. A native board that is neither used nor excluded is an error."""
    boards = [b for b in native_boards(root) if exclusion(b) is None]
    directories = sorted({b.split("/")[1] for b in boards})
    result, used = [], set()
    for stack in CONFIG["stacks"]:
        directory = stack["directory"]
        prefix = f"panels/{directory}/"
        layers = [b for b in boards if b.startswith(prefix) and b.count("/") == prefix.count("/") + stack["boards"].count("/")
                  and fnmatch.fnmatchcase(b[len(prefix):], stack["boards"])]
        if not layers:
            raise ValueError(f"{directory}: the configured stack matches no native board")
        numbers = [int(re.search(r"(?:-L|strip-mine-)(\d\d)", Path(b).name).group(1)) for b in layers]
        if numbers != list(range(1, len(layers) + 1)):
            raise ValueError(f"{directory}: layers are not numbered 1 to {len(layers)}: {numbers}")
        used.update(layers)
        title = re.sub(r"^\d+ ", "", family(directory, root)["title"])
        if "variant" in stack:
            title += f" ({stack['variant']})"
        result.append({"id": stack.get("id", directory), "title": title, "kind": "layered", "directory": prefix[:-1],
                       "family": "panels/" + family(directory, root)["slug"], "role": stack.get("role", "selected"),
                       "gapMm": stack["gapMm"], "gapSource": stack["gapSource"], "boards": layers})
    stacked = {s["directory"] for s in CONFIG["stacks"]}
    for directory in directories:
        if directory in stacked:
            continue
        own = [b for b in boards if b.split("/")[1] == directory]
        if len(own) != 1:
            raise ValueError(f"{directory}: {len(own)} native boards; describe the stack or exclusion in config.json")
        used.update(own)
        group = family(directory, root)
        siblings = sum(any(fnmatch.fnmatchcase(d, p) for p in group["patterns"]) for d in directories)
        result.append({"id": directory, "title": single_title(directory, group["title"], siblings), "kind": "panel",
                       "directory": f"panels/{directory}", "family": "panels/" + group["slug"], "role": "selected", "boards": own})
    if missed := sorted(set(boards) - used):
        raise ValueError(f"Native boards without a model or an exclusion: {missed}")
    for printable in CONFIG["printables"]:
        result.append({"id": printable["id"], "title": printable["title"], "kind": "printable", "directory": "_3dp",
                       "family": None, "role": "selected", "note": printable["note"], "source": printable["source"]})
    known = {p["source"] for p in CONFIG["printables"]}
    for path in sorted((root / "_3dp").rglob("*")):
        relative = str(path.relative_to(root))
        if path.is_file() and path.suffix.lower() in {".3mf", ".stl", ".step", ".stp", ".fcstd"} and relative not in known:
            raise ValueError(f"Printable without a model: {relative}")
    return sorted(result, key=lambda item: item["id"])


def model_paths(item: dict) -> list[str]:
    """Model files of an item, relative to the output directory, in layer order."""
    if item["kind"] == "layered":
        return [f"{item['id']}/L{n:02d}.glb" for n in range(1, len(item["boards"]) + 1)]
    return [f"{item['id']}/{item['id']}.glb"]


def stage_path(item: dict) -> str:
    return f"{item['id']}/{item['id']}.stage.json"


def balanced(text: str, start: int) -> str:
    depth = 0
    for match in re.compile(r'"(?:[^"\\]|\\.)*"|[()]').finditer(text, start):
        depth += {"(": 1, ")": -1}.get(match.group(), 0)
        if depth == 0:
            return text[start:match.end()]
    raise ValueError("Unbalanced s-expression")


def appearance(board: str, root: Path = ROOT) -> dict:
    """Colour names for a board, each with its evidence. Unstated ones are neutral."""
    text = (root / board).read_text()
    found = {}
    at = text.find("(stackup")
    if at >= 0:
        stackup = balanced(text, at)
        where = "native board stackup"
        if color := re.search(r'\(layer "F\.Mask"[^\n]*?\(color "([^"]+)"', stackup):
            found["mask"] = (color.group(1).lower(), where)
        if silk := re.search(r'\(layer "F\.Silk[^"]*"[^\n]*?\(color "([^"]+)"', stackup):
            found["silkscreen"] = (silk.group(1).lower(), where)
        if re.search(r'\(material "FR-?4"', stackup):
            found["base"] = ("fr4", where)
        if finish := re.search(r'\(copper_finish "([^"]+)"', stackup):
            name = {"ENIG": "gold", "Lead-free HASL": "hasl"}.get(finish.group(1))
            if name:
                found["copper"] = (name, where)
    for rule in CONFIG["appearance"]:
        if fnmatch.fnmatchcase(board, rule["pattern"]):
            for part in ("mask", "copper", "base", "silkscreen"):
                if part in rule:
                    found[part] = (rule[part], rule["evidence"])
    result = {}
    for part in ("mask", "copper", "base", "silkscreen"):
        name, evidence = found.get(part, ("neutral", None))
        result[part] = {"name": name, "color": CONFIG["colors"][part][name], "evidence": evidence, "illustrative": evidence is None}
    return result
