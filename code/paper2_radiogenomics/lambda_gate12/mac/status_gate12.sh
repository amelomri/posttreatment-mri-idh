#!/usr/bin/env bash
# STATUS (one screen; read-only, costs nothing): instance state and time, cost so far, phase, jobs done / running /
# failed / pending, GPU memory and utilisation, estimate, last log lines, which reports exist.
#   bash ~/paper2_radiogenomics/lambda_gate12/mac/status_gate12.sh
# If the instance is already terminated: the last STATUS.md seen by this script is shown (a terminated instance cannot
# be read); the final STATUS.md / FAILURE.md are on amel-filesystem: copy them with fetch_gate12.sh.
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ -f "$SESSION_FILE" ]] || { echo "no session ($SESSION_FILE): nothing was launched with go_gate12.sh"; exit 0; }
source "$SESSION_FILE"
api() { "$PY_MAC" "$API_PY" "$@"; }
D="$MAC_RESULTS/$RUN_ID"; mkdir -p "$D"
read -r st ip itype fs < <(api instance "$INSTANCE_ID")
H=$(python3 -c "import time; print(round((time.time() - $LAUNCH_EPOCH) / 3600, 2))")
echo "instance $INSTANCE_ID ($ITYPE): $st | run $RUN_ID | launched $(date -r "$LAUNCH_EPOCH" '+%F %T') | $H h | about \$$(python3 -c "print(round($H * $PRICE, 2))") at \$$PRICE/h"
if [[ "$st" == active ]]; then
  SSH="ssh $SSH_OPTS ubuntu@$ip"
  R="~/g12/runs/$RUN_ID"
  if $SSH "test -f $R/STATUS.md" 2>/dev/null; then
    $SSH "cat $R/STATUS.md" | tee "$D/STATUS_last.md"
    echo; echo "--- GPU now"; $SSH "nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv,noheader" 2>/dev/null
    echo "--- last log lines"; $SSH "tail -12 $R/logs/scheduler.log 2>/dev/null || tail -12 $R/logs/run.log"
    $SSH "test -f $R/FAILURE.md" && { echo "--- FAILURE.md"; $SSH "head -20 $R/FAILURE.md"; }
  else
    echo "(no STATUS.md yet: phase 0, environment / checks)"; $SSH "tail -15 $R/logs/run.log" 2>/dev/null
  fi
else
  echo "the instance is not running ($st)."
  if [[ -f "$D/STATUS_last.md" ]]; then echo "--- last STATUS.md seen by this script:"; cat "$D/STATUS_last.md"; fi
  echo; echo "Final STATUS.md / FAILURE.md / reports are on amel-filesystem ($REMOTE_BASE/runs/$RUN_ID):"
  echo "  bash $KIT_LOCAL/mac/fetch_gate12.sh   (starts a small instance only to copy them, after asking you)"
fi
