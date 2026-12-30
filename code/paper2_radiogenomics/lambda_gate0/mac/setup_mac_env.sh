#!/usr/bin/env bash
# Mac: the Python environment of the Gate 0 kit (~/venvs/gate0), same pinned versions as on Lambda
# (scikit-learn 1.5.2, XGBoost 2.1.4, PyRadiomics 3.1.0, TabPFN 2.0.9, torch 2.7.0). Used by mac/local_test.py,
# mac/3_finalize_part_a.sh and mac/4_gate0_true.sh. Created on 2026-11-29; re-running is harmless.
#   bash ~/paper2_radiogenomics/lambda_gate0/mac/setup_mac_env.sh
set -euo pipefail
source "$(dirname "$0")/../config.sh"
V=~/venvs/gate0; UV=~/venvs/uvtool/bin/uv
[[ -f /opt/homebrew/opt/libomp/lib/libomp.dylib ]] || brew install libomp      # XGBoost needs the OpenMP runtime
[[ -x "$V/bin/python" ]] || "$UV" venv -q --python 3.10 "$V"
"$UV" pip install -q --python "$V/bin/python" -r "$KIT_LOCAL/remote/requirements_gate0.txt" setuptools wheel versioneer \
      pykwalify PyWavelets six "torch==2.7.0"
"$UV" pip install -q --python "$V/bin/python" --no-build-isolation "git+https://github.com/AIM-Harvard/pyradiomics.git@v3.1.0"
"$UV" pip install -q --python "$V/bin/python" "tabpfn==2.0.9" "numpy==1.26.4" "scikit-learn==1.5.2"
"$V/bin/python" -c "
import importlib
for m in ['numpy', 'pandas', 'sklearn', 'xgboost', 'radiomics', 'SimpleITK', 'pyarrow', 'torch', 'tabpfn']:
    print(f'   {m:<10}', getattr(importlib.import_module(m), '__version__', '?'))"
echo "ready: $V"
