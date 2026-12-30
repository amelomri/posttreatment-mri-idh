#!/usr/bin/env bash
# STEP 5 (Mac only). PART B steps 3-8: the real Gate 0 on the true IDH labels (REPORT 2). Runs once.
#   GATE0_APPROVED=yes bash ~/paper2_radiogenomics/lambda_gate0/mac/5_gate0_true.sh
# First verifies that PREREGISTRATION.md (and its frozen copy), the code, the split and the feature tables match the lock
# written by 4_prereg_freeze.sh (frozen dated copy; no git); refuses otherwise. Then: primary comparison, secondary models, RQ1, exploratory
# 1p/19q, sensitivity;
# writes <results>/outputs/gate0_TRUE/report.md (one table of all AUROCs and differences with CIs, the criterion in one
# sentence, date and time, hashes). Stops there. About 1-2 h on the Mac (8 cores; inner threshold fits included).
set -euo pipefail
source "$(dirname "$0")/../config.sh"
[[ "${GATE0_APPROVED:-}" == yes ]] || { echo "Refused: run as  GATE0_APPROVED=yes bash $0"; exit 1; }
[[ -n "${CAFFEINATED:-}" ]] || exec env CAFFEINATED=1 caffeinate -i bash "$0" "$@"
RUN_ID=$(cat "$MAC_RESULTS/CURRENT_RUN"); D="$MAC_RESULTS/$RUN_ID"; O="$D/outputs"
[[ -f "$D/PREREG_FROZEN.md" && -f "$D/gate0_lock.json" ]] || { echo "PREREGISTRATION not frozen (run 4_prereg_freeze.sh): stop"; exit 1; }
PY=~/venvs/gate0/bin/python
SPLIT=$(cat "$D/FINAL_SPLIT_PATH")
FEAS="$DATACHECK/out/appendixB_final_$RUN_ID"
export PYTHONPATH="$KIT_LOCAL" G0_PROJECT="$PROJECT_LOCAL" G0_RUN="$D" G0_BASE="$BUNDLE" \
       G0_PREREG="$PROJECT_LOCAL/PREREGISTRATION.md" G0_LOCK="$D/gate0_lock.json" G0_JOBS=8 OMP_NUM_THREADS=1
unset G0_QUICK
cd "$KIT_LOCAL"
echo "== lock check"
"$PY" -m g0.gate0 --verify-lock --tables "$O/tables" --split "$SPLIT"
echo "== Gate 0, true labels ($(date '+%F %T'))"
"$PY" -m g0.gate0 --mode true --tables "$O/tables" --split "$SPLIT" --eligibility "$FEAS/patients_appendix_b.csv" \
     2>&1 | tee "$D/gate0_TRUE.log"
echo
echo "== result"
"$PY" -c "import json; r = json.load(open('$O/gate0_TRUE/result.json')); print(r['sentence']); print('started', r['started'], 'finished', r['finished'])"
echo "report: $O/gate0_TRUE/report.md"
