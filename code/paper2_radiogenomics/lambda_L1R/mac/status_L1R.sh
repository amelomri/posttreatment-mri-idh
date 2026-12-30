#!/usr/bin/env bash
# STATUS of L1R (one screen, read-only): instance state, time and cost so far, the run's STATUS, last log lines.
#   bash ~/paper2_radiogenomics/lambda_L1R/mac/status_L1R.sh
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ -f "$SESSION_FILE" ]] || { echo "no session ($SESSION_FILE): nothing was launched with go_L1R.sh"; exit 0; }
source "$SESSION_FILE"
api() { "$PY_MAC" "$API_PY" "$@"; }
read -r st ip _ _ < <(api instance "$INSTANCE_ID")
H=$(python3 -c "import time; print(round((time.time() - $LAUNCH_EPOCH) / 3600, 2))")
echo "instance $INSTANCE_ID ($ITYPE): $st | run $RUN_ID | launched $(date -r "$LAUNCH_EPOCH" '+%F %T') | $H h | about \$$(python3 -c "print(round($H * $PRICE, 2))") at \$$PRICE/h"
if [[ "$st" == active ]]; then
  SSH="ssh $SSH_OPTS ubuntu@$ip"
  R="~/$REMOTE_RUNS/$RUN_ID"
  $SSH "cat $R/STATUS 2>/dev/null; echo '--- last log lines'; tail -15 $R/logs/run.log 2>/dev/null; test -f $R/FAILURE.md && { echo '--- FAILURE.md'; head -15 $R/FAILURE.md; }"
else
  echo "the instance is not running ($st). Copied results (if any): $MAC_RESULTS/$RUN_ID"
fi
