#!/usr/bin/env bash
# Python environment for the Gate 0 kit, on the instance's local disk (rebuilt every session; ~5-10 min).
#   bash setup_env.sh <venv folder> <outputs folder>
set -euo pipefail
VENV="${1:?venv}"; OUTD="${2:?outputs}"
KIT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ ! -f "$VENV/.gate0_ok" ]]; then
  python3 -m venv --system-site-packages "$VENV"
  "$VENV/bin/pip" install -q -U pip setuptools wheel
  "$VENV/bin/pip" install -q -r "$KIT/remote/requirements_gate0.txt"
  python3 -c "import os, sys, sysconfig; sys.exit(not os.path.exists(os.path.join(sysconfig.get_paths()['include'], 'Python.h')))" \
    || sudo apt-get install -y -qq python3-dev
  # PyRadiomics 3.1.0 (release tag; same as scripts/00_setup_env.sh of the project), built against the pinned numpy
  "$VENV/bin/pip" install -q versioneer pykwalify PyWavelets six
  "$VENV/bin/pip" install -q --no-build-isolation "git+https://github.com/AIM-Harvard/pyradiomics.git@v3.1.0" \
    || "$VENV/bin/pip" install -q "numpy==1.26.4" "git+https://github.com/AIM-Harvard/pyradiomics.git@v3.1.0"
  # TabPFN (optional: if it cannot be installed or its weights cannot be downloaded, its models are skipped)
  "$VENV/bin/pip" install -q "tabpfn==2.0.9" "numpy==1.26.4" "scikit-learn==1.5.2" \
    || echo "WARNING: TabPFN not installed (its models will be skipped)"
  touch "$VENV/.gate0_ok"
fi
mkdir -p "$OUTD/env"
"$VENV/bin/python" - <<'PY'
import importlib
for m in ["numpy", "pandas", "scipy", "sklearn", "xgboost", "radiomics", "SimpleITK", "nibabel", "pyarrow", "torch", "tabpfn"]:
    try:
        x = importlib.import_module(m)
        print(f"   {m:<10} {getattr(x, '__version__', '?')}")
    except Exception as e:
        print(f"   {m:<10} NOT AVAILABLE ({type(e).__name__})")
try:
    import torch
    print("   GPU:", torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none")
except Exception as e:
    print("   torch not available:", e)
PY
"$VENV/bin/pip" freeze > "$OUTD/env/pip_freeze_lambda.txt"
"$VENV/bin/python" -c "import radiomics, numpy; assert numpy.__version__.startswith('1.'), numpy.__version__"
echo "environment ready: $VENV"
