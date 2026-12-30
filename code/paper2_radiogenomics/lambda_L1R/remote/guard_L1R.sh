#!/usr/bin/env bash
# Stuck-run guard of L1R (own session, started by run_L1R.sh). Every minute: if the run ended (END) the guard exits;
# on a STOP request from the Mac (stop_L1R.sh) or after 60 min without progress (HEARTBEAT), it stops the run, writes
# FAILURE.md, waits for the Mac copy (at most 30 min) and terminates the instance. No time limit otherwise.
#   bash guard_L1.sh <run folder> <run pid>
R="${1:?run folder}"; MAIN="${2:?run pid}"
# shellcheck disable=SC1091
source "$(dirname "$0")/common_L1R.sh"
while sleep 60; do
  [[ -f "$R/END" ]] && exit 0
  if [[ -f "$R/STOP" ]]; then
    why="STOP requested from the Mac (stop_L1R.sh)"
  else
    hb=$(cat "$R/HEARTBEAT" 2>/dev/null || date +%s)
    (( $(date +%s) - hb > 3600 )) || continue
    why="stuck: no progress for 60 min"
  fi
  echo "$(date '+%F %T') $why: stopping the run"
  pg=$(ps -o pgid= -p "$MAIN" 2>/dev/null | tr -d ' ')
  [[ -n "$pg" ]] && kill -TERM -- "-$pg" 2>/dev/null
  sleep 10
  { echo "# L1R FAILURE ($(date '+%F %T'))"; echo; echo "**What failed:** $why"; echo
    echo "The run was stopped by the guard. No file was opened beyond what the log shows. The instance terminates itself."
    echo; echo '## Last 150 lines of the run log'; echo '```'; tail -150 "$R/logs/run.log"; echo '```'; } > "$R/FAILURE.md"
  printf "phase: FAILED\nupdated: %s\n%s\n" "$(date '+%F %T')" "$why" > "$R/STATUS"
  touch "$R/END"
  wait_fetched
  terminate "$why"
  exit 0
done
