#!/usr/bin/env bash
# WATCH L1R (started by go_L1R.sh; can be re-run at any time; Ctrl-C stops only the watching, never the run).
# Every 2 min: instance state and the run's STATUS. When the run has ended (DONE or FAILURE): the run folder is copied
# to the Mac, FETCHED is written (the instance then terminates itself), the termination is confirmed (after 10 min
# without it, the instance is terminated through the API), and the L1R report is shown.
#   bash ~/paper2_radiogenomics/lambda_L1R/mac/watch_L1R.sh
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ -f "$SESSION_FILE" ]] || { echo "no session ($SESSION_FILE): nothing was launched with go_L1R.sh"; exit 0; }
source "$SESSION_FILE"
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }
D="$MAC_RESULTS/$RUN_ID"; mkdir -p "$D"
RR="$REMOTE_RUNS/$RUN_ID"
fetched=0; t_fetched=0
while true; do
  read -r st ip _ _ < <(api instance "$INSTANCE_ID")
  H=$(python3 -c "import time; print(round((time.time() - $LAUNCH_EPOCH) / 3600, 2))")
  if [[ "$st" != active ]]; then
    say "instance $INSTANCE_ID: $st ($H h, about \$$(python3 -c "print(round($H * $PRICE, 2))"))"
    [[ "$st" == booting ]] && { sleep 60; continue; }
    break
  fi
  SSH="ssh $SSH_OPTS ubuntu@$ip"
  line=$($SSH "cat ~/$RR/STATUS 2>/dev/null | tr '\n' ' '; test -f ~/$RR/END && echo ' [END]'" 2>/dev/null)
  say "$H h | ${line:-(no answer over SSH)}"
  [[ -n "$line" ]] && echo "$line" > "$D/STATUS_last"
  if [[ "$line" == *"[END]"* && $fetched == 0 ]]; then
    say "the run has ended: copying the run folder to $D"
    if rsync -a -e "ssh $SSH_OPTS" "ubuntu@$ip:~/$RR/" "$D/"; then
      $SSH "touch ~/$RR/FETCHED" && { fetched=1; t_fetched=$(date +%s); say "copied; FETCHED written: the instance terminates itself now"; }
    else
      say "copy failed; retrying in 2 min"
    fi
  fi
  if [[ $fetched == 1 ]] && (( $(date +%s) - t_fetched > 600 )); then
    say "still active 10 min after the copy: terminating through the API"; api terminate "$INSTANCE_ID"
  fi
  sleep $([[ $fetched == 1 ]] && echo 30 || echo 120)
done
echo "STATE=$st" >> "$SESSION_FILE"
if [[ $fetched == 0 ]]; then
  say "the run folder was not copied by this script. It is on amel-filesystem: ~/$RR (copied at the next launch)."
  [[ -f "$D/STATUS_last" ]] && { echo "last status seen:"; cat "$D/STATUS_last"; }
  exit 1
fi
if [[ -f "$D/DONE" ]]; then
  say "L1R DONE. Report: $D/REORIENT_REPORT.md"
  sed -n "1,30p" "$D/REORIENT_REPORT.md"
else
  say "L1R did NOT finish: $D/FAILURE.md"; head -12 "$D/FAILURE.md"
fi
