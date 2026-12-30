#!/usr/bin/env bash
# STEP 3 (Mac only; no Lambda, no true-label model). Completes Part A after the Lambda run and writes REPORT 1.
#   bash ~/paper2_radiogenomics/lambda_gate0/mac/3_part_a_report.sh
# Stops at the first failed check:
#   1. the copied results match their SHA-256 list (Part A step 8); Part A re-checked on the Mac on the copied
#      results (g0.parta_checks --mac: amendment of 2026-11-29, documented duplicate resolutions, one-sided shuffled
#      rule incl. the extra random-forest permutations; self-test and shuffled runs repeated on the Mac with TabPFN,
#      mac/2b_mac_checks_tabpfn.sh); the Lambda verdict is shown, the Mac verdict must be PASSED
#   2. the final split on the Mac has the frozen SHA-256 (step 4)
#   3. counts and feasibility CSV on the final split with the protocol v6 data rules, UCSD available vs final (steps 4-5)
#   4. REPORT 1 (step 9): <results>/REPORT_1.md, for the supervisors, before any Gate 0 result
set -euo pipefail
source "$(dirname "$0")/../config.sh"
RUN_ID=$(cat "$MAC_RESULTS/CURRENT_RUN"); D="$MAC_RESULTS/$RUN_ID"; O="$D/outputs"
PY=~/venvs/gate0/bin/python
say() { echo; echo "== $*"; }

say "1. results of $RUN_ID"
( cd "$O" && shasum -a 256 -c --quiet SHA256SUMS ) || { echo "copied results do not match SHA256SUMS: stop"; exit 1; }
echo "   $(wc -l < "$O/SHA256SUMS" | tr -d ' ') files verified (features, split, code, environment)"
"$PY" -c "import json; r = json.load(open('$O/PART_A_LAMBDA.json')); print('   Lambda verdict (rules written before the run):', 'PASSED' if r['passed'] else 'FAILED')"
[[ -f "$D/mac_partA/gate0_shuffled_tabpfn/all_metrics.csv" && -f "$D/mac_partA/shuffled_extra_rf/summary.json" ]] || {
  echo "   Mac runs with TabPFN (self-test, 3 shuffled permutations) and extra random-forest permutations"
  bash "$KIT_LOCAL/mac/2b_mac_checks_tabpfn.sh" || { echo "Mac checks with TabPFN failed: stop"; exit 1; }; }
rc=0
( cd "$KIT_LOCAL" && PYTHONPATH="$KIT_LOCAL" G0_PROJECT="$PROJECT_LOCAL" G0_RUN="$D" G0_BASE="$BUNDLE" \
    "$PY" -m g0.parta_checks --mac > "$D/mac_partA/parta_checks_mac.log" 2>&1 ) || rc=$?
"$PY" - "$D/mac_partA/PART_A_MAC.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
for k, v in r["checks"].items():
    print(f"   {'ok ' if v else 'BAD'} {k}")
PY
[[ $rc -eq 0 ]] || { echo "Part A (Mac re-check) did not pass: stop and report ($D/mac_partA/09_part_a_mac.md)"; exit 1; }
echo "   Part A (Mac re-check): PASSED"

say "2. final split"
SPLIT=$("$PY" -c "
import json, sys
s = json.load(open('$O/split/FINAL.json'))['split_folder']
print('$D/outputs/split/v2' if '/outputs/split/v2' in s else '$APPB/frozen/work')")
want=$("$PY" -c "import json; print(json.load(open('$O/split/FINAL.json'))['splits_json_sha256'])")
got=$(shasum -a 256 "$SPLIT/splits.json" | cut -d' ' -f1)
[[ "$got" == "$want" ]] || { echo "split on the Mac ($SPLIT) has SHA-256 $got, frozen $want: stop"; exit 1; }
echo "$SPLIT" > "$D/FINAL_SPLIT_PATH"
echo "   $SPLIT  SHA-256 $got"

say "3. counts and feasibility CSV on the final split (protocol v6 data rules)"
FEAS="$DATACHECK/out/appendixB_final_$RUN_ID"
[[ -f "$FEAS/appendix_b_A1_A10_v6.csv" ]] || "$PY" "$KIT_LOCAL/mac/feasibility_v6.py" --split "$SPLIT" --out "$FEAS" > /dev/null
echo "   $FEAS/appendix_b_A1_A10_v6.csv"

say "4. REPORT 1"
"$PY" "$KIT_LOCAL/mac/report1.py" --run "$D" --split "$SPLIT" --feas "$FEAS" --copy-to ~/paper2_gate0_reports
echo
echo "Send ~/paper2_gate0_reports/REPORT_1.md (with the folder REPORT_1_images) to the supervisors. Next (Part B):"
echo "   bash $KIT_LOCAL/mac/4_prereg_freeze.sh"
