#!/usr/bin/env bash
# STATUS (read-only, costs nothing): instance state, hours and cost so far, rehearsal result, STATUS.md, GPU memory.
#   bash ~/paper2_radiogenomics/lambda_ablation_20261228/kit/mac/status_ablation.sh A1     (A1,A3 ...; no argument: all)
set -uo pipefail
source "$(dirname "$0")/../config.sh"
api() { "$PY_MAC" "$API_PY" "$@"; }
one() {
  local SF="$1"
  ( source "$SF"
    read -r st ip _ _ < <(api instance "$INSTANCE_ID")
    H=$(python3 -c "import time; print(round((time.time() - $LAUNCH_EPOCH) / 3600, 2))")
    C=$(python3 -c "print(round($H * $PRICE, 2))")
    echo "=== $VARIANTS: instance $INSTANCE_ID ($ITYPE) $st | run $RUN_ID | $H h | about \$$C (billing until YOU terminate it)"
    grep '^STATE=' "$SF" | tail -1
    if [[ "$st" == active ]]; then
      SSH="ssh $SSH_OPTS ubuntu@$ip"
      R="~/g12/runs/$RUN_ID"
      $SSH "if test -f $R/REHEARSAL_REPORT.md; then grep -m1 'Rehearsal:' $R/REHEARSAL_REPORT.md; else echo '(rehearsal report not written yet)'; fi" 2>/dev/null
      $SSH "test -f $R/READY_FOR_COPY.txt && cat $R/READY_FOR_COPY.txt" 2>/dev/null
      $SSH "if test -f $R/STATUS.md; then sed -n 1,30p $R/STATUS.md; else tail -8 $R/logs/run.log; fi" 2>/dev/null
      $SSH "test -f $R/FAILURE.md && { echo '--- FAILURE.md'; head -15 $R/FAILURE.md; }" 2>/dev/null
      echo "--- GPU now (used, total, utilisation): $($SSH 'nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv,noheader' 2>/dev/null)"
    fi )
}
if [[ -n "${1:-}" ]]; then
  SF="$MAC_RESULTS/.session_$(tag_of "$1")"
  [[ -f "$SF" ]] || { echo "no session $SF"; exit 1; }
  one "$SF"
else
  for SF in "$MAC_RESULTS"/.session_*; do [[ -f "$SF" ]] && one "$SF"; done
fi
