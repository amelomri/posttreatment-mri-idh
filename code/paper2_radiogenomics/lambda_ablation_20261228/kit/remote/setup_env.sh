#!/usr/bin/env bash
# Clean, pinned Python environment on the instance's local disk (NOT the system Python; no system site-packages).
#   bash setup_env.sh <venv folder> <log folder>
# torch 2.7.0 + torchvision 0.22.0 from the PyTorch CUDA 12.6 index, then every other package at the exact version of
# requirements_ablation.txt; `pip check` must pass. Reused if the requirements did not change (marker with their hash).
set -euo pipefail
VENV="${1:?venv}"; LOGD="${2:?logs}"
KIT="$(cd "$(dirname "$0")/.." && pwd)"
REQ="$KIT/remote/requirements_ablation.txt"
H=$(sha256sum "$REQ" | cut -c1-16)
if [[ -f "$VENV/.ablation_ok" && "$(cat "$VENV/.ablation_ok")" == "$H" ]]; then
  echo "environment reused: $VENV"
else
  rm -rf "$VENV"
  python3 -m venv "$VENV" || { sudo apt-get install -y -qq python3-venv && python3 -m venv "$VENV"; }
  "$VENV/bin/pip" install -q -U pip==25.3 setuptools wheel
  for i in 1 2 3; do
    "$VENV/bin/pip" install -q "torch==2.7.0" "torchvision==0.22.0" --index-url https://download.pytorch.org/whl/cu126 && break
    echo "torch download failed (attempt $i); retrying in 30 s"; sleep 30
  done
  for i in 1 2 3; do
    "$VENV/bin/pip" install -q -r "$REQ" && break
    echo "pip install failed (attempt $i); retrying in 30 s"; sleep 30
  done
  "$VENV/bin/pip" check
  echo "$H" > "$VENV/.ablation_ok"
fi
mkdir -p "$LOGD"
"$VENV/bin/pip" freeze > "$LOGD/pip_freeze.txt"
"$VENV/bin/python" -c "import torch, numpy; print('torch', torch.__version__, 'cuda', torch.version.cuda, 'available', torch.cuda.is_available(), '| numpy', numpy.__version__)"
