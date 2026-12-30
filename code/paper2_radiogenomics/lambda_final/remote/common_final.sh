# Shared by run_final.sh and guard_final.sh on the instance (sourced). Needs P (this instance's persistent folder on
# amel-filesystem), L (instance disk) and INSTANCE_ID.
terminate() {   # terminate <reason>: the instance terminates itself through the Lambda API (key in ~/.lambda_env)
  echo "$(date '+%F %T') terminating: $1" | tee -a "$P/TERMINATION.txt"
  if [[ "${FIN_DRY_TERMINATE:-}" == 1 ]]; then echo "DRY RUN: the Lambda API would now terminate ${INSTANCE_ID:-?}" | tee -a "$P/TERMINATION.txt"; return; fi
  [[ -f "$HOME/.lambda_env" && -n "${INSTANCE_ID:-}" ]] || { echo "no API key or INSTANCE_ID: CANNOT TERMINATE (instance left running)" | tee -a "$P/TERMINATION.txt"; return; }
  # shellcheck disable=SC1091
  source "$HOME/.lambda_env"
  local r i
  for i in 1 2 3 4 5; do
    r=$(curl -s -m 30 -u "$K:" https://cloud.lambdalabs.com/api/v1/instance-operations/terminate \
         -H "Content-Type: application/json" -d "{\"instance_ids\":[\"$INSTANCE_ID\"]}")
    echo "terminate response: $r" >> "$P/TERMINATION.txt"
    [[ "$r" == *terminated_instances* ]] && return
    sleep 30
  done
}

final_copy() {   # logs and A0 of this instance to amel-filesystem, with checksums verified
  mkdir -p "$P/logs"
  rsync -a "$L/logs/" "$P/logs/" 2>/dev/null
  ( cd "$P" && find . -type f ! -name SHA256SUMS ! -name FETCHED -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS \
    && sha256sum -c --quiet SHA256SUMS ) && echo "$(date '+%F %T') final copy verified" \
    || echo "$(date '+%F %T') FINAL COPY NOT VERIFIED"
}

wait_fetched() {   # main instance: the Mac copies the results, then writes FETCHED; at most 30 min
  local i
  for i in $(seq 1 90); do
    [[ -f "$P/FETCHED" ]] && { echo "$(date '+%F %T') the Mac copied the results"; return; }
    date +%s > "$L/guard_beat"; sleep 20
  done
  echo "$(date '+%F %T') not copied by the Mac within 30 min: the results stay on amel-filesystem"
}
