#!/usr/bin/env bash
# Parts A, B and C without stopping between them; stops only if a check fails. Run it ONLY AFTER YOU launched the
# instance (step2_launch.sh): this script never launches one.
#   ALPTDG_DUA_CONFIRMED=yes GATE0_APPROVED=yes bash ~/paper2_radiogenomics/lambda_gate0/mac/run_all.sh
# Order:
#   0. pre-flight on the Mac (no Lambda): environment, local test passed, Part C counts, bundle refreshed
#   1. Part A on Lambda (2_run_on_lambda.sh): extraction, duplicate check, split, leak check, 3 shuffled permutations,
#      copy to the Mac, instance terminated, cost
#   2. Part A on the Mac (3_part_a_report.sh) -> REPORT 1 delivered (notification + opened + copied to the reports folder)
#   3. Part B (4_prereg_freeze.sh): PREREGISTRATION.md filled, frozen dated read-only copy + SHA-256 + date and time
#      (no git, nothing pushed), lock written and verified
#   4. Part B (5_gate0_true.sh): Gate 0 on the true labels -> REPORT 2 delivered
# Every step checks its own results and exits non-zero on a failure; this script then stops and says where.
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ "${ALPTDG_DUA_CONFIRMED:-}" == yes && "${GATE0_APPROVED:-}" == yes ]] || {
  echo "Run as:  ALPTDG_DUA_CONFIRMED=yes GATE0_APPROVED=yes bash $0"; exit 1; }
[[ -n "${CAFFEINATED:-}" ]] || exec env CAFFEINATED=1 caffeinate -i bash "$0" "$@"
M="$KIT_LOCAL/mac"; PY=~/venvs/gate0/bin/python
REPORTS=~/paper2_gate0_reports; mkdir -p "$REPORTS"
LOG="$REPORTS/run_all_$(date +%Y%m%d_%H%M).log"
exec > >(tee -a "$LOG") 2>&1
step() { echo; echo "################ $(date '+%F %T') $*"; }
notify() { osascript -e "display notification \"$2\" with title \"Paper 2: $1\" sound name \"Glass\"" 2>/dev/null || true; }
fail() { echo; echo "STOPPED: $1 (log: $LOG)"; notify "STOPPED" "$1"; exit 1; }
deliver() {   # deliver <name> <file>
  local dst="$REPORTS/$1_$(basename "$(dirname "$2")")_$(date +%Y%m%d_%H%M).md"
  cp "$2" "$dst"; open "$dst" 2>/dev/null || true
  notify "$1 ready" "$dst"; echo ">>> $1 READY: $dst"
}

step "0. pre-flight (Mac only)"
[[ -x "$PY" ]] || fail "no ~/venvs/gate0 (bash $M/setup_mac_env.sh)"
grep -q "ALL STEPS OK" ~/paper2_gate0_lambda/local_test/REPORT.md 2>/dev/null || fail "the local test has not passed (~/paper2_gate0_lambda/local_test/REPORT.md)"
grep -q "\[\[FINAL_SPLIT_SHA256\]\]" "$PROJECT_LOCAL/PREREGISTRATION.md" || fail "PREREGISTRATION.md is already filled in: a run was frozen before"
"$PY" "$M/partc_independent_seg.py" --out ~/paper2_datacheck/out/partC_counts_$(date +%Y-%m-%d) > /dev/null \
  && echo "Part C.1 counts: ~/paper2_datacheck/out/partC_counts_$(date +%Y-%m-%d)/PART_C1.md (C.2: partC_counts_2026-11-29/PART_C2.md)" \
  || fail "Part C.1 counts"
bash "$M/1_prepare_bundle.sh" || fail "bundle"
source "$SESSION_FILE" 2>/dev/null; [[ -n "${INSTANCE_ID:-}" ]] || fail "no instance in the session file: launch it first (step2_launch.sh)"

step "1. Part A on Lambda"
bash "$M/2_run_on_lambda.sh" || fail "2_run_on_lambda.sh"
RUN_ID=$(cat "$MAC_RESULTS/CURRENT_RUN"); D="$MAC_RESULTS/$RUN_ID"
[[ -f "$D/SESSION_COST.txt" ]] && cat "$D/SESSION_COST.txt"
grep -q "ALL STOPPED" "$D/SESSION_COST.txt" 2>/dev/null || notify "check Lambda" "the instance list was not empty after the run: run check_instances.sh"

step "2. Part A on the Mac: counts, feasibility CSV, REPORT 1"
bash "$M/3_part_a_report.sh" || fail "Part A check (see $D/outputs/reports/09_part_a.md)"
deliver "REPORT_1" "$D/REPORT_1.md"

step "3. Part B: PREREGISTRATION.md frozen (dated copy, SHA-256, date and time) and lock"
bash "$M/4_prereg_freeze.sh" || fail "PREREGISTRATION freeze / lock"
cat "$D/PREREG_FROZEN.md"

step "4. Part B: Gate 0 on the true labels"
bash "$M/5_gate0_true.sh" || fail "Gate 0 (true labels)"
deliver "REPORT_2" "$D/outputs/gate0_TRUE/report.md"
step "ALL DONE: reports in $REPORTS"
