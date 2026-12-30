#!/usr/bin/env bash
# STATUS OF ALL INSTANCES (read-only, costs nothing): the main run and every helper launched with go_worker_amend.sh.
#   bash ~/paper2_radiogenomics/lambda_amend/mac/status_all_amend.sh          (short: header, jobs, running, events)
#   FULL=1 bash .../status_all_amend.sh                                         (the full status of each instance)
set -uo pipefail
source "$(dirname "$0")/../config.sh"
api() { "$PY_MAC" "$API_PY" "$@"; }
TOT=0
for S in "$MAC_RESULTS/.session" "$MAC_RESULTS/.session_indep" "$MAC_RESULTS"/.session_w*; do
  [[ -f "$S" ]] || continue
  name="B eligible-fold pass"; [[ "$S" == *_w* ]] && name="helper ${S##*_}"; [[ "$S" == *_indep ]] && name="B independent pass"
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
    echo "not running ($st); its results are on amel-filesystem (results_amend.sh)"
  fi
done
if [[ -f "$MAC_RESULTS/.session_nnunet" ]]; then     # amendment A (independent nnU-Net)
  unset IP LAUNCH_EPOCH; source "$MAC_RESULTS/.session_nnunet"
  read -r st ip _ _ < <(api instance "$INSTANCE_ID")
  H=""; [[ -n "${LAUNCH_EPOCH:-}" ]] && H=$(python3 -c "import time; print(round((time.time() - $LAUNCH_EPOCH) / 3600, 2))")
  echo "================ A nnU-Net: $INSTANCE_ID $ITYPE $st | run $RUN_ID${H:+ | $H h since launch}"
  if [[ "$st" == active ]]; then
    [[ -n "$H" ]] && TOT=$(python3 -c "print($TOT + $H * $PRICE)")
    ssh $SSH_OPTS "ubuntu@$ip" 'bash -s' 2>/dev/null <<'REMOTE'
R=~/nn/logs/run.log
L=$(ls -t ~/nn/results/Dataset905_IndepPost/*/fold_all/training_log_*.txt 2>/dev/null | head -1)
if [ ! -f "$R" ]; then echo "phase: no nnU-Net run on this instance (upload only, or the run is being started)"; exit 0; fi
echo "phase: $(grep '^=====' "$R" | tail -1 | sed 's/^===== //')"
if [ -z "$L" ]; then echo "first epoch: training not started yet (environment + dataset 905 take about 15-20 min after STARTED)"; exit 0; fi
n=$(grep -c "Epoch time:" "$L")
if [ "$n" -ge 1 ]; then
  echo "FIRST EPOCH COMPLETED: epoch time $(grep -m1 'Epoch time:' "$L" | sed 's/.*Epoch time: //'), train_loss $(grep -m1 ': train_loss' "$L" | sed 's/.*train_loss //')"
  avg=$(grep "Epoch time:" "$L" | tail -20 | sed 's/.*Epoch time: //; s/ s.*//' | awk '{s+=$1} END {printf "%.1f", s/NR}')
  echo "epochs completed: $n of 1000; recent epochs $avg s each; about $(awk -v a="$avg" -v n="$n" 'BEGIN {printf "%.1f", a*(1000-n)/3600}') h of training left"
else
  echo "first epoch: NOT completed yet (training log $(basename "$L"); last line: $(tail -1 "$L" | cut -c1-100))"
fi
REMOTE
    [[ $? == 255 ]] && echo "(not reachable over SSH right now; retry in a few minutes)"
  else
    echo "not running ($st); its logs are on amel-filesystem (results_amend.sh)"
  fi
fi
echo "================ running instances now: $(api instances | wc -l | tr -d ' '); cost of the active ones so far about \$$(python3 -c "print(round($TOT, 2))")"
