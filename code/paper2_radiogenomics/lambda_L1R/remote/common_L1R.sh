# Shared by run_L1R.sh and guard_L1R.sh on the instance (sourced). Needs R (run folder) and INSTANCE_ID.
beat() { date +%s > "$R/HEARTBEAT"; }

terminate() {   # terminate <reason>: the instance terminates itself through the Lambda API (key in ~/.lambda_env)
  echo "$(date '+%F %T') terminating: $1" | tee -a "$R/TERMINATION.txt"
  if [[ "${L1R_DRY_TERMINATE:-}" == 1 ]]; then echo "DRY RUN: the Lambda API would now terminate ${INSTANCE_ID:-?}" | tee -a "$R/TERMINATION.txt"; return; fi
  [[ -f "$HOME/.lambda_env" && -n "${INSTANCE_ID:-}" ]] || { echo "no API key or INSTANCE_ID: CANNOT TERMINATE (instance left running)" | tee -a "$R/TERMINATION.txt"; return; }
  # shellcheck disable=SC1091
  source "$HOME/.lambda_env"
  local r i
  for i in 1 2 3 4 5; do
    r=$(curl -s -m 30 -u "$K:" https://cloud.lambdalabs.com/api/v1/instance-operations/terminate \
         -H "Content-Type: application/json" -d "{\"instance_ids\":[\"$INSTANCE_ID\"]}")
    echo "terminate response: $r" >> "$R/TERMINATION.txt"
    [[ "$r" == *terminated_instances* ]] && return
    sleep 30
  done
}

wait_fetched() {   # the Mac copies the run folder, then writes FETCHED; at most 30 min, then terminate anyway
  local i
  for i in $(seq 1 90); do
    [[ -f "$R/FETCHED" ]] && { echo "$(date '+%F %T') the Mac copied the run folder"; return; }
    beat; sleep 20
  done
  echo "$(date '+%F %T') not copied by the Mac within 30 min: the report stays on amel-filesystem"
}
