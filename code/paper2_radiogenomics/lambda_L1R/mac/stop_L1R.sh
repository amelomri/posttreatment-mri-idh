#!/usr/bin/env bash
# EMERGENCY STOP of L1R: the run is stopped within about 1 min (FAILURE.md written), this script copies the run folder
# to the Mac (watch_L1R.sh) and the instance terminates itself. If the instance cannot be reached over SSH, it is
# terminated directly through the API.
#   bash ~/paper2_radiogenomics/lambda_L1R/mac/stop_L1R.sh
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ -f "$SESSION_FILE" ]] || { echo "no session ($SESSION_FILE)"; exit 1; }
source "$SESSION_FILE"
api() { "$PY_MAC" "$API_PY" "$@"; }
read -r st ip _ _ < <(api instance "$INSTANCE_ID")
[[ "$st" == active || "$st" == booting ]] || { echo "instance $INSTANCE_ID is $st: nothing to stop"; exit 0; }
read -r -p "Stop L1R run $RUN_ID and terminate $INSTANCE_ID? Type yes: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }
if ssh $SSH_OPTS "ubuntu@$ip" "touch ~/$REMOTE_RUNS/$RUN_ID/STOP" 2>/dev/null; then
  echo "STOP requested; watching until the run folder is copied and the instance has terminated"
  exec caffeinate -i bash "$KIT_LOCAL/mac/watch_L1R.sh"
fi
echo "instance not reachable over SSH: terminating through the API (the run folder stays on amel-filesystem)"
api terminate "$INSTANCE_ID"
