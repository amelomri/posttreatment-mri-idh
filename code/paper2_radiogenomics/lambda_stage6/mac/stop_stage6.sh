#!/usr/bin/env bash
# EMERGENCY STOP: the run stops its jobs (they keep their last checkpoint), writes the reports, copies everything to
# amel-filesystem with checksums, and terminates the instance. If the instance does not terminate within 20 min (or
# cannot be reached), it is terminated directly through the API.
#   bash ~/paper2_radiogenomics/lambda_stage6/mac/stop_stage6.sh
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ -f "$SESSION_FILE" ]] || { echo "no session ($SESSION_FILE)"; exit 1; }
source "$SESSION_FILE"
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }
read -r st ip _ _ < <(api instance "$INSTANCE_ID")
[[ "$st" == active || "$st" == booting ]] || { echo "instance $INSTANCE_ID is $st: nothing to stop"; exit 0; }
read -r -p "Stop run $RUN_ID and terminate $INSTANCE_ID? Type yes: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }
SSH="ssh $SSH_OPTS ubuntu@$ip"
if $SSH "touch ~/g12/runs/$RUN_ID/STOP" 2>/dev/null; then
  say "STOP requested: the run saves everything and terminates itself (usually 3-10 min)"
  for i in $(seq 1 40); do
    read -r st _ _ _ < <(api instance "$INSTANCE_ID")
    [[ "$st" == terminated || "$st" == gone ]] && { say "terminated by the run (everything saved)"; exit 0; }
    sleep 30
  done
  say "not terminated after 20 min: saving once more, then terminating through the API"
  $SSH "cd ~/$REMOTE_BASE/code/kit && G12_RUN=~/g12/runs/$RUN_ID G12_PERSIST=~/$REMOTE_BASE/runs/$RUN_ID \
        PYTHONPATH=. timeout 600 ~/g12/venv/bin/python -m g12.sync --final" 2>/dev/null
else
  say "instance not reachable over SSH: terminating through the API (results up to the last 15-min sync are on amel-filesystem)"
fi
api terminate "$INSTANCE_ID"
