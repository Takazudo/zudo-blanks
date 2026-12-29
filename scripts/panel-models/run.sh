#!/usr/bin/env bash
# Regenerate the panel models: run.sh [--only <item id>...]
# Needs Docker, and Python with requirements.txt (PANEL_MODELS_PYTHON names it).
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
repo=$(cd -- "$here/../.." && pwd -P)
source "$here/pin.env"
python=${PANEL_MODELS_PYTHON:-python3}
work=${PANEL_MODELS_WORK:-/tmp/zudo-blanks-panel-models}
mkdir -p "$work"
chmod 777 "$work" # The container writes as its own user.

docker image inspect "$KICAD_IMAGE" >/dev/null 2>&1 || docker pull "$KICAD_IMAGE"
cd "$here"
# Boards that were extracted before and have not changed are skipped. Largest first.
stale=$("$python" - "$work" "$@" <<'PY'
import json, sys
from pathlib import Path
from inventory import ROOT, digest, items
work, only = Path(sys.argv[1]), set(sys.argv[3:])
def current(board):
    found = work / board / "board.json"
    return found.is_file() and json.loads(found.read_text())["sha256"] == digest(ROOT / board)
boards = [b for i in items() if not only or i["id"] in only for b in i.get("boards", [])]
print("\n".join(sorted((b for b in boards if not current(b)), key=lambda b: -(ROOT / b).stat().st_size)))
PY
)
if [[ -n $stale ]]; then
  xargs -r -P "$(nproc)" -n 1 docker run --rm --network none \
    -v "$repo:/repo:ro" -v "$work:/work" "$KICAD_IMAGE" python3 /repo/scripts/panel-models/extract.py <<<"$stale"
fi
"$python" build.py --work "$work" "$@"
[[ ! -f $repo/circuit/publication/assets.json ]] || "$python" publish.py
"$python" check.py
