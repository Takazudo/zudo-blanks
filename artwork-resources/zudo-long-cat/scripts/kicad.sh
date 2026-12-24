#!/usr/bin/env bash
# Pinned kicad-cli without network access. Set KICAD_CLI to use a local binary.
set -euo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd -P)
if [[ -n ${KICAD_CLI:-} ]]; then exec "$KICAD_CLI" "$@"; fi
image=${KICAD_IMAGE:-kicad/kicad@sha256:3f4a01786dfbe803a65f345c3342b765db9add913f5e9448f8356793714ddc34}
exec docker run --rm --network none --user "$(id -u):$(id -g)" \
  --mount "type=bind,src=$repo,dst=$repo" --mount type=bind,src=/tmp,dst=/tmp \
  --workdir "$repo" --env HOME=/tmp --entrypoint kicad-cli "$image" "$@"
