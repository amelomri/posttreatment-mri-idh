#!/usr/bin/env bash
# STATUS OF ALL INSTANCES (read-only, costs nothing): the main run and every helper launched with go_worker_gate12.sh.
#   bash ~/paper2_radiogenomics/lambda_gate12/mac/status_all_gate12.sh          (short: header, jobs, running, events)
#   FULL=1 bash .../status_all_gate12.sh                                         (the full status of each instance)
set -uo pipefail
source "$(dirname "$0")/../config.sh"
api() { "$PY_MAC" "$API_PY" "$@"; }
TOT=0
for S in "$MAC_RESULTS/.session" "$MAC_RESULTS"/.session_w*; do
  [[ -f "$S" ]] || continue
  name=main; [[ "$S" == *_w* ]] && name="helper ${S##*_}"
  unset IP; source "$S"
  read -r st ip _ _ < <(api instance "$INSTANCE_ID")
  H=$(python3 -c "import time; print(round((time.time() - $LAUNCH_EPOCH) / 3600, 2))")
  echo "================ $name: $INSTANCE_ID $st | run $RUN_ID | $H h since launch"
  if [[ "$st" == active ]]; then
    TOT=$(python3 -c "print($TOT + $H * $PRICE)")
    R="~/g12/runs/$RUN_ID"
    if [[ -n "${FULL:-}" ]]; then
      ssh $SSH_OPTS "ubuntu@$ip" "cat $R/STATUS.md 2>/dev/null || tail -8 $R/logs/run.log"
    else
      ssh $SSH_OPTS "ubuntu@$ip" "if [ -f $R/STATUS.md ]; then grep -E '^- (phase|jobs|GPU|reports):' $R/STATUS.md; \
        sed -n '/^Running:/,/^Last events:/p' $R/STATUS.md | grep '^- '; grep -E '^Helper ' $R/STATUS.md; \
        echo 'last events:'; tail -4 $R/STATUS.md; else echo '(phase 0: setup / checks)'; tail -3 $R/logs/run.log; fi" 2>/dev/null \
        || echo "(not reachable over SSH right now)"
    fi
  else
    echo "not running ($st); its results are on amel-filesystem (results_gate12.sh)"
  fi
done
echo "================ running instances now: $(api instances | wc -l | tr -d ' '); cost of the active ones so far about \$$(python3 -c "print(round($TOT, 2))")"
