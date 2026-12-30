#!/usr/bin/env bash
# Step 7 = Phase 1 Gate 0 (CPU; runs on the laptop, laptop/README.md): classical models on the cross-validation folds
# only, then the Gate 0 report (work/tables/phase1_gate0.md).
#   For E1 (pre), E2 (post), E5 (joint) and both tasks (idh = binary IDH, PRIMARY; subtype = 3-class, secondary):
#   age only (logistic regression); B1 volumetric + logistic regression; B2 PyRadiomics + L1 logistic regression,
#   Random Forest, XGBoost (+ TabPFN if installed); B1 and B2 also with age added; E5 cohort-only floor.
#   Treatment variables are never features (clinical.py).
# Runs PAR models at a time (default 6), each with CLASSICAL_THREADS threads (default 4). Logs: work/predictions/logs.
#   RQ3=1 bash scripts/07_classical.sh    Lambda, after the nnU-Net masks and the OOF features (step 6 MASKS=OOF):
#                                         expert-trained models applied to OOF-mask features + phase1 rq3 (not Gate 0)
#   HELDOUT=1 ...                         step 9 only (locked before: PAPER2_UNLOCK_HELDOUT)
source "$(dirname "$0")/common.sh"
work() { $PY -c "from radiogenomics.io_utils import paths; print(paths()['work']['$1'])"; }   # configs/paths.yaml
LOGS="$(work predictions)/logs"; mkdir -p "$LOGS"
B2="l1_logreg random_forest xgboost"
$PY -c "import tabpfn" 2>/dev/null && B2="$B2 tabpfn"
JOBS_FILE=$(mktemp)
jobs_for() {   # jobs_for <setting> <task> [extra args, e.g. --heldout]
  local S=$1 K=$2; shift 2
  echo "--setting $S --task $K --features none --clinical age --model logreg $*"
  for A in "" "--clinical age"; do
    echo "--setting $S --task $K --features volumetric_expert $A --model logreg $*"
    for M in $B2; do echo "--setting $S --task $K --features pyradiomics_expert $A --model $M $*"; done
  done
}
if [[ -n "${HELDOUT:-}" ]]; then
  for S in E1 E2 E3 E4 E5; do for K in idh subtype; do jobs_for $S $K --heldout >> "$JOBS_FILE"; done; done
  for K in idh subtype; do echo "--setting E5 --task $K --features none --model cohort_only --heldout" >> "$JOBS_FILE"; done
elif [[ -n "${RQ3:-}" ]]; then
  for S in E2 E5; do for K in idh subtype; do
    for A in "" "--clinical age"; do
      echo "--setting $S --task $K --features volumetric_expert $A --test-features volumetric_OOF --model logreg" >> "$JOBS_FILE"
      for M in $B2; do
        echo "--setting $S --task $K --features pyradiomics_expert $A --test-features pyradiomics_OOF --model $M" >> "$JOBS_FILE"
      done
    done
  done; done
else
  for S in E1 E2 E5; do for K in idh subtype; do jobs_for $S $K >> "$JOBS_FILE"; done; done
  for K in idh subtype; do echo "--setting E5 --task $K --features none --model cohort_only" >> "$JOBS_FILE"; done
fi
sed -i.bak 's/[[:space:]]*$//' "$JOBS_FILE" && rm -f "$JOBS_FILE.bak"   # xargs -L: a trailing blank joins lines
echo "$(wc -l < "$JOBS_FILE" | tr -d ' ') classical runs, ${PAR:-6} at a time"
export PY LOGS CLASSICAL_THREADS="${CLASSICAL_THREADS:-4}" OMP_NUM_THREADS="${CLASSICAL_THREADS:-4}"
xargs -P "${PAR:-6}" -L 1 bash -c '[[ -n "${P2_DYLD:-}" ]] && export DYLD_FALLBACK_LIBRARY_PATH="$P2_DYLD"; \
  name=$(echo "$@" | tr " " "_" | tr -d "-"); \
  if "$PY" -m radiogenomics.classical "$@" > "$LOGS/$name.log" 2>&1; then echo "$(date +%H:%M) done   $*"; \
  else echo "$(date +%H:%M) FAILED $* (log: $LOGS/$name.log)"; fi' _ < "$JOBS_FILE" | tee "$JOBS_FILE.out"
FAILS=$(grep -c "FAILED" "$JOBS_FILE.out" || true)
rm -f "$JOBS_FILE" "$JOBS_FILE.out"
if [[ -z "${HELDOUT:-}" ]]; then
  if [[ -n "${RQ3:-}" ]]; then $PY -m radiogenomics.phase1 rq3; else $PY -m radiogenomics.phase1 gate0; fi
  $PY -m radiogenomics.freeze
fi
if [[ "$FAILS" != 0 ]]; then
  echo "$FAILS classical run(s) FAILED (logs in $LOGS): fix and re-run this step; finished runs are simply redone"; exit 1
fi
