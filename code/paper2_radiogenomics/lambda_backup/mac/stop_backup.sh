#!/usr/bin/env bash
# EMERGENCY STOP of the checkpoint backup: terminates the backup instance through the Lambda API (after you type yes)
# and confirms it. Copies already verified on the Mac are kept; a later go_backup.sh skips them.
#   bash ~/paper2_radiogenomics/lambda_backup/mac/stop_backup.sh
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ -f "$SESSION_FILE" ]] || { echo "no session ($SESSION_FILE)"; exit 1; }
source "$SESSION_FILE"
api() { "$PY_MAC" "$API_PY" "$@"; }
read -r st _ < <(api instance "$INSTANCE_ID")
[[ "$st" == terminated || "$st" == gone ]] && { echo "instance $INSTANCE_ID is $st: nothing to stop"; exit 0; }
read -r -p "Terminate backup instance $INSTANCE_ID (run $RUN_ID, status $st)? Type yes: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }
api terminate "$INSTANCE_ID"
for i in $(seq 1 30); do
  read -r st _ < <(api instance "$INSTANCE_ID")
  [[ "$st" == terminated || "$st" == gone ]] && { echo "instance $INSTANCE_ID: $st"; exit 0; }
  sleep 10
done
echo "instance $INSTANCE_ID still '$st' after 5 min: check the Lambda dashboard"
exit 1
