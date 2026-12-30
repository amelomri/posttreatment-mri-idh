#!/usr/bin/env bash
# Stuck guard of the checkpoint backup (on the instance's own disk, started by go_backup.sh). Every minute: if the Mac
# wrote DONE, exit; if the Mac has not been in contact for 30 min (ALIVE not touched: go_backup.sh stopped, the Mac
# slept or lost its connection), the instance terminates itself through the Lambda API (key in ~/.lambda_env, 600).
# No time limit otherwise. Nothing is written on amel-filesystem.
#   INSTANCE_ID=<id> bash guard_BK.sh <work folder>
W="${1:?work folder}"
while sleep 60; do
  [[ -f "$W/DONE" ]] && { echo "$(date '+%F %T') DONE: guard exits"; exit 0; }
  age=$(( $(date +%s) - $(stat -c %Y "$W/ALIVE" 2>/dev/null || date +%s) ))
  (( age > 1800 )) || continue
  echo "$(date '+%F %T') no contact from the Mac for $((age / 60)) min: terminating ${INSTANCE_ID:-?}"
  [[ -f "$HOME/.lambda_env" && -n "${INSTANCE_ID:-}" ]] || { echo "no API key or INSTANCE_ID: CANNOT TERMINATE"; exit 1; }
  # shellcheck disable=SC1091
  source "$HOME/.lambda_env"
  for i in 1 2 3 4 5; do
    r=$(curl -s -m 30 -u "$K:" https://cloud.lambdalabs.com/api/v1/instance-operations/terminate \
         -H "Content-Type: application/json" -d "{\"instance_ids\":[\"$INSTANCE_ID\"]}")
    echo "terminate response: $r"
    [[ "$r" == *terminated_instances* ]] && exit 0
    sleep 30
  done
done
