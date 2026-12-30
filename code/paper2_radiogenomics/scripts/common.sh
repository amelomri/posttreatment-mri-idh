# sourced by every step: project folder on the path, stop on the first error
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="$HERE/src${PYTHONPATH:+:$PYTHONPATH}"
cd "$HERE"
VENV="${VENV:-$HOME/venvs/paper2}"                    # built by 00_setup_env.sh (instance disk: rebuilt every session)
if [[ -z "${PY:-}" ]]; then
  if [[ -x "$VENV/bin/python" ]]; then PY="$VENV/bin/python"; else PY=python3; fi
fi
FS="${FS:-$HOME/amel-filesystem}"                     # Lambda persistent filesystem (also /lambda/nfs/amel-filesystem)
# BraTS 2024 matching (brats_overlap.py): the 1350 reference masks on Lambda; elsewhere (laptop) the CV-pool volumes
BRATS_LABELS="${BRATS_LABELS:-$FS/brats/nnunet_data/nnUNet_preprocessed/Dataset902_BraTS2024Post/gt_segmentations}"
if [[ -d "$BRATS_LABELS" ]]; then BRATS_MATCH=(--brats-labels "$BRATS_LABELS")
else BRATS_MATCH=(--pool-volumes "$HERE/models/nnunet_v1/cv_pool_volumes.csv"); fi
# macOS only (local tests): XGBoost needs libomp, shipped with PyTorch. macOS removes DYLD_* variables when it starts a
# system program (bash, xargs), so the path is kept in P2_DYLD and re-exported here and in each xargs job.
if [[ "$(uname)" == "Darwin" ]]; then
  export P2_DYLD="${P2_DYLD:-$("$PY" -c "import os, torch; print(os.path.dirname(torch.__file__) + '/lib')" 2>/dev/null || true)}"
  export DYLD_FALLBACK_LIBRARY_PATH="$P2_DYLD"
fi
