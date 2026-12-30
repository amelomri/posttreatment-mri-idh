#!/usr/bin/env bash
# Laptop (Gate 0, CPU only): Python environment for steps 2, 3, 5 (expert masks only), 6, 7 and the data checks.
# Linux, or Windows 11 + WSL2 Ubuntu (run inside Ubuntu, keep project and data in the Linux file system, e.g.
# ~/paper2_radiogenomics and ~/paper2_data: /mnt/c is slow). No CUDA, no nnU-Net inference, no deep training here.
#   bash laptop/setup_laptop.sh            -> ~/venvs/paper2 (the scripts find it automatically)
set -euo pipefail
cd "$(dirname "$0")/.."
VENV="${VENV:-$HOME/venvs/paper2}"
PYBIN="${PYBIN:-python3}"
"$PYBIN" -c 'import sys; v = sys.version_info; sys.exit(0 if (3, 10) <= v[:2] <= (3, 12) else 1)' || {
  echo "need Python 3.10-3.12 (found $("$PYBIN" --version)); e.g. sudo apt install python3.11 python3.11-venv python3.11-dev, then PYBIN=python3.11"; exit 1; }
if ! "$PYBIN" -c "import sysconfig, os, sys; sys.exit(not os.path.exists(os.path.join(sysconfig.get_paths()['include'], 'Python.h')))"; then
  echo "installing the Python headers and a C compiler (PyRadiomics builds a C extension)"
  sudo apt-get update -qq && sudo apt-get install -y -qq python3-dev python3-venv build-essential git unzip
fi
[[ -x "$VENV/bin/python" ]] || "$PYBIN" -m venv "$VENV"
P="$VENV/bin/pip"
"$P" install -q -U pip wheel
# CPU-only PyTorch (needed by TabPFN and imported by the data code; no CUDA build: Gate 0 does not use the GPU)
"$P" install -q torch --index-url https://download.pytorch.org/whl/cpu
"$P" install -q "numpy<2" "scipy>=1.10" "pandas>=2.0" "nibabel>=5.0" "scikit-learn>=1.3" "pyyaml>=6.0" "xgboost>=2.0" \
  "SimpleITK>=2.3" "openpyxl>=3.1"
# PyRadiomics 3.1.0 from the release tag (the PyPI wheels stop at Python 3.9; the current GitHub version needs numpy>=2)
"$P" install -q "numpy<2" "git+https://github.com/AIM-Harvard/pyradiomics.git@v3.1.0"
# TabPFN (optional B2 model; the weights need a Prior Labs licence acceptance, see DATA.md "Tools")
"$P" install -q tabpfn || echo "TabPFN not installed (optional): Gate 0 runs without it"
"$VENV/bin/python" - <<'PY'
import numpy, pandas, sklearn, xgboost, radiomics, SimpleITK, nibabel, torch
print("environment OK | numpy", numpy.__version__, "| pandas", pandas.__version__, "| scikit-learn", sklearn.__version__,
      "| xgboost", xgboost.__version__, "| pyradiomics", radiomics.__version__, "| torch", torch.__version__)
try:
    import tabpfn; print("tabpfn", tabpfn.__version__)
except Exception as e:
    print("tabpfn: not available (optional)", type(e).__name__)
PY
echo "Python for all steps: $VENV/bin/python (scripts/common.sh picks it up)"
