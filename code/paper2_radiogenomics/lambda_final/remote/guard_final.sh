#!/usr/bin/env bash
# Stuck-run guard of one Phase A instance (own session, started by run_final.sh). Every minute: if the run ended (END)
# the guard exits; on a STOP request (this instance: <local>/STOP or <persist>/STOP; all instances: claims/STOP is
# handled by the runner) or after 60 min without progress (newest of the heartbeat files), it stops the run, copies,
# and terminates the instance. No time limit otherwise.
#   bash guard_final.sh <persist folder> <local folder> <run pid> <role>
P="${1:?}"; L="${2:?}"; MAIN="${3:?}"; ROLE="${4:?}"
# shellcheck disable=SC1091
source "$(dirname "$0")/common_final.sh"
newest() { local m=0 t f; for f in "$L/phase_beat" "$L/runner_beat" "$L/beat_gpu" "$L/beat_cpu" "$L/guard_beat"; do
  [[ -f "$f" ]] || continue; t=$(stat -c %Y "$f" 2>/dev/null || stat -f %m "$f"); (( t > m )) && m=$t; done; echo "$m"; }
while sleep 60; do
  [[ -f "$P/END" ]] && exit 0
  if [[ -f "$L/STOP" || -f "$P/STOP" ]]; then
    why="STOP requested from the Mac"
  else
    nb=$(newest); [[ "$nb" == 0 ]] && continue
    (( $(date +%s) - nb > 3600 )) || continue
    why="stuck: no progress for 60 min"
  fi
  echo "$(date '+%F %T') $why: stopping the run"
  pg=$(ps -o pgid= -p "$MAIN" 2>/dev/null | tr -d ' ')
  [[ -n "$pg" ]] && kill -TERM -- "-$pg" 2>/dev/null
  sleep 15
  { echo "# FAILURE ($(date '+%F %T'))"; echo; echo "**What failed:** $why"; echo
    echo "Stopped by the guard. The instance terminates itself."; echo
    echo '## Last 150 lines of the run log'; echo '```'; tail -150 "$L/logs/run.log"; echo '```'; } > "$P/FAILURE.md"
  echo "$(date '+%F %T') exit_code=99 $why" > "$P/RUN_DONE"
  final_copy
  touch "$P/END"
  [[ "$ROLE" == main ]] && wait_fetched
  terminate "$why"
  exit 0
done
