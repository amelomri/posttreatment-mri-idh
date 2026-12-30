#!/usr/bin/env bash
# STEP 2b (Mac only; no Lambda, no true labels). TabPFN did not load in the Lambda environment (run
# gate0v6_20261129_1213), so the Lambda self-test and shuffled runs used the nested pipeline without TabPFN. This
# repeats both on the Mac with the full pipeline as preregistered (TabPFN required: stops if it cannot load), on the
# copied features and the final split:
#   1. extra shuffled random-forest permutations (if not done yet)
#   2. Gate 0 self-test (permuted labels)   -> <run>/mac_partA/gate0_selftest_tabpfn/
#   3. Gate 0 on 3 shuffled permutations    -> <run>/mac_partA/gate0_shuffled_tabpfn/
#   bash ~/paper2_radiogenomics/lambda_gate0/mac/2b_mac_checks_tabpfn.sh
set -euo pipefail
source "$(dirname "$0")/../config.sh"
[[ -n "${CAFFEINATED:-}" ]] || exec env CAFFEINATED=1 caffeinate -i bash "$0" "$@"
RUN_ID=$(cat "$MAC_RESULTS/CURRENT_RUN"); D="$MAC_RESULTS/$RUN_ID"; O="$D/outputs"; MP="$D/mac_partA"
PY=~/venvs/gate0/bin/python
mkdir -p "$MP"
export PYTHONPATH="$KIT_LOCAL" G0_PROJECT="$PROJECT_LOCAL" G0_RUN="$D" G0_BASE="$BUNDLE" G0_JOBS=8 OMP_NUM_THREADS=1 \
       G0_REQUIRE_TABPFN=1
unset G0_QUICK G0_NO_TABPFN
cd "$KIT_LOCAL"
if [[ ! -f "$MP/shuffled_extra_rf/summary.json" ]]; then
  echo "== $(date '+%F %T') extra shuffled random-forest permutations"
  "$PY" -m g0.shuffled_extra --split "$O/split/v2" --out "$MP/shuffled_extra_rf" --seeds 1-23 --jobs 8 \
      --lambda-shuffled "$O/gate0_shuffled/all_metrics.csv" > "$MP/shuffled_extra_rf.log" 2>&1
fi
if [[ ! -f "$MP/gate0_selftest_tabpfn/checks.json" ]]; then
  echo "== $(date '+%F %T') self-test with TabPFN"
  "$PY" -m g0.gate0 --selftest --split "$O/split/v2" --out "$MP/gate0_selftest_tabpfn" > "$MP/gate0_selftest_tabpfn.log" 2>&1 \
    || { echo "self-test FAILED: $MP/gate0_selftest_tabpfn.log"; exit 1; }
fi
tail -3 "$MP/gate0_selftest_tabpfn/report.md"
echo "== $(date '+%F %T') 3 shuffled permutations with TabPFN"
"$PY" -m g0.gate0 --mode shuffled --split "$O/split/v2" --out "$MP/gate0_shuffled_tabpfn" > "$MP/gate0_shuffled_tabpfn.log" 2>&1 \
  || echo "shuffled run: checks not all passed (the Part A re-check decides; see $MP/gate0_shuffled_tabpfn/report.md)"
[[ -f "$MP/gate0_shuffled_tabpfn/all_metrics.csv" ]] || { echo "shuffled run did not finish: $MP/gate0_shuffled_tabpfn.log"; exit 1; }
echo "== $(date '+%F %T') done"
