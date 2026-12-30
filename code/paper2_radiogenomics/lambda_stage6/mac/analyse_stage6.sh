#!/usr/bin/env bash
# Mac analysis of the final stage (development part); called by results_stage6.sh with the run folders on the Mac:
#   bash analyse_stage6.sh <stage-6 run folder> [<helper run folder> ...]
# Gate 0 environment and code (radiomics), development tables only. Steps skip what is already done.
set -uo pipefail
source "$(dirname "$0")/../config.sh"
G0K="$PROJECT_LOCAL/lambda_gate0"; G0RUN=~/paper2_gate0_lambda/gate0v6_20261129_1213
export G0_BASE=~/paper2_gate0_bundle G0_RUN="$G0RUN" G0_PROJECT="$PROJECT_LOCAL" G0_JOBS=8 OMP_NUM_THREADS=1 \
       PYTHONPATH="$G0K:$KIT_LOCAL:$KIT_LOCAL/mac" G12_INPUTS="$BUNDLE/inputs" S6_FINAL="${S6_FINAL:-$MAC_RESULTS/FINAL}"
PY=~/venvs/gate0/bin/python
[[ -f ~/paper2_gate0_bundle/data/UCSF-ALPTDG/PID0001/PID0001_time1_t1.nii.gz ]] || { echo "ALPTDG images not readable (encrypted disk mounted?)"; exit 1; }
mkdir -p "$S6_FINAL"; LOG="$S6_FINAL/analysis.log"
step() { echo "$(date '+%T') $1"; "$PY" "$KIT_LOCAL/mac/stage6_mac.py" "$@" --roots "${ROOTS[@]}" >> "$LOG" 2>&1 \
         && echo "$(date '+%T')   $1 done" || { echo "$(date '+%T')   $1 FAILED (see $LOG)"; return 1; }; }
ROOTS=("$@")
"$PY" -c "import json,sys; t=json.load(open('$S6_FINAL/final_thresholds.json'))['thresholds']; sys.exit(t['robust']['threshold'] is None)" 2>/dev/null \
  || step refit                                       # (again once the robust runs are complete)
[[ -f "$S6_FINAL/rq3_radiomics_predictions.csv" ]] || step rq3rad
[[ -f "$S6_FINAL/xai_volumetric.csv" ]] || step xaivol
step report
( cd "$S6_FINAL" && shasum -a 256 final_thresholds.json final_models/*.joblib > SHA256_final_models.txt )
echo "report: $S6_FINAL/REPORT_STAGE6_DEV.md"
echo "thresholds (SHA-256 to record in DECISIONS_LOG): $(shasum -a 256 "$S6_FINAL/final_thresholds.json" | cut -d' ' -f1)"
