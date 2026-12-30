#!/usr/bin/env bash
# Rehearsal of the LAPTOP Gate 0 run (laptop/run_gate0.sh, all stages) on fake data, on the Mac: no nnU-Net masks, no
# BraTS reference masks (CV-pool volumes), expert-only cache. Lighter PyRadiomics settings (shape + first order +
# GLCM) to keep it short; the full settings are run by tests/local/run_local_test.sh. Never touches Lambda.
#   bash tests/local/run_laptop_rehearsal.sh [folder, default ~/paper2_laptop_rehearsal]
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
T="${1:-$HOME/paper2_laptop_rehearsal}"
PY="${PY:-$HOME/venvs/paper2_local/bin/python}"
export PY PYTHONPATH="$HERE/src" PAPER2_CONFIG_DIR="$T/configs" PAPER2_DATA_ROOT="$T/data" PAPER2_PREREG="$T/PREREGISTRATION.md"
export JOBS="${JOBS:-6}" EXPORT_DIR="$T"
[[ "$(uname)" == "Darwin" ]] && export DYLD_FALLBACK_LIBRARY_PATH="$("$PY" -c "import os, torch; print(os.path.dirname(torch.__file__) + '/lib')")"
cd "$HERE"
mkdir -p "$T" && touch "$T/.paper2_local_test"     # marks a test folder for make_fake_data.py
mkdir -p "$T/logs"
N=0
step() { local name=$1; shift; local t0=$SECONDS; N=$((N + 1))
  if "$@" > "$T/logs/$name.log" 2>&1; then printf "PASS %2d %-28s %5ss\n" $N "$name" $((SECONDS - t0))
  else printf "FAIL %2d %-28s (log: %s)\n" $N "$name" "$T/logs/$name.log"; tail -30 "$T/logs/$name.log"; exit 1; fi; }
must_fail() { ! "$@"; }
light() { "$PY" - "$T" <<'EOF'
import sys, yaml
from pathlib import Path
T = Path(sys.argv[1])
p = yaml.safe_load(open("configs/radiomics_params.yaml"))
p["featureClass"] = {"shape": [], "firstorder": [], "glcm": []}
(T / "configs/radiomics_params.yaml").write_text("# laptop rehearsal: lighter\n" + yaml.safe_dump(p))
EOF
}
prereg() { h=$( (sha256sum "$T/work/splits.json" 2>/dev/null || shasum -a 256 "$T/work/splits.json") | cut -d' ' -f1)
  sed "s/SHA-256 of splits.json: _*/SHA-256 of splits.json: $h/" PREREGISTRATION.md > "$T/PREREGISTRATION.md"; }
check() { "$PY" - "$T" <<'EOF'
import sys
from pathlib import Path
import numpy as np, pandas as pd
T = Path(sys.argv[1]); W = T / "work"
dc = (W / "audit/data_checks.md").read_text()
assert "FAILED" not in dc and "## 4." in dc, dc[:2000]
m = pd.read_csv(W / "brats_matches.csv")
assert m.match.str.startswith("pool volume").all(), m.match.value_counts()
ov = pd.read_csv(W / "brats_overlap.csv")
assert "not_in_cv_pool" in set(ov.status), set(ov.status)
caches = sorted((W / "cache").glob("*.npz"))
with np.load(caches[0]) as z:
    assert bool(z["expert_only"]) and "mask_M1" not in z.files and "mask_expert" in z.files, z.files
g0 = (W / "tables/phase1_gate0.md").read_text()
assert "Gate 0 verdict: PASS" in g0 or "Gate 0 verdict: FAIL" in g0, g0[:1500]
man = pd.read_csv(W / "manifest.csv")
assert not man.t2f.str.startswith("/").any(), "manifest paths must be relative to data_root"
tars = list(T.glob("paper2_gate0_*.tar.gz"))
assert tars, "export missing"
print("rehearsal OK:", [l for l in g0.splitlines() if "verdict" in l][0][:200], "|", len(caches), "cache files |", tars[0].name)
EOF
}

echo "laptop rehearsal in $T"
step fake_data           "$PY" tests/local/make_fake_data.py "$T"
step light_radiomics     light
step stage_data          env STAGE=data bash laptop/run_gate0.sh
step stage_split         env STAGE=split bash laptop/run_gate0.sh
step gate0_needs_ok      must_fail env STAGE=gate0 bash laptop/run_gate0.sh
step gate0_needs_prereg  must_fail env STAGE=gate0 GATE0_APPROVED=yes PAPER2_PREREG="$HERE/PREREGISTRATION.md" bash laptop/run_gate0.sh
step prereg_filled       prereg
step stage_gate0         env STAGE=gate0 GATE0_APPROVED=yes bash laptop/run_gate0.sh
step stage_export        env STAGE=export bash laptop/run_gate0.sh
step checks              check
echo "LAPTOP REHEARSAL PASSED. Outputs in $T/work"
