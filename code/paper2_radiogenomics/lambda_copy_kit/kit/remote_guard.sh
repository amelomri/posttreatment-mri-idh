#!/usr/bin/env bash
# On the instance (started by copykit.py; instance disk only, nothing on amel-filesystem). Every GUARD_EVERY seconds
# (60): exits when the PC wrote DONE; terminates the instance through the Lambda API (key in ~/.lambda_env, 600) when
#   - the PC has not been in contact for NO_CONTACT_SEC seconds (3 h; ALIVE not touched: the PC stopped, slept or lost
#     its network for that long), or
#   - the instance is older than MAX_SEC seconds (30 h + 15 min by default: the PC's own 30 h limit, plus a margin).
#   INSTANCE_ID=<id> LAUNCH_EPOCH=<s> MAX_SEC=<s> NO_CONTACT_SEC=<s> GUARD_EVERY=<s> bash remote_guard.sh <work folder>
# COPYKIT_API is a synthetic-test hook (fake API on http://127.0.0.1 only); it is never set on a real instance.
W="${1:?work folder}"
EVERY="${GUARD_EVERY:-60}"
NOCONTACT="${NO_CONTACT_SEC:-10800}"
APIS="https://cloud.lambdalabs.com/api/v1 https://cloud.lambda.ai/api/v1"
[[ "${COPYKIT_API:-}" == http://127.0.0.1:* ]] && APIS="$COPYKIT_API"
echo $$ > "$W/guard.pid"
echo "$(date '+%F %T') guard started for ${INSTANCE_ID:-?} (pid $$): no-contact limit ${NOCONTACT} s, age limit ${MAX_SEC} s"
while sleep "$EVERY"; do
  [[ -f "$W/DONE" ]] && { echo "$(date '+%F %T') DONE: guard exits"; exit 0; }
  now=$(date +%s)
  age=$(( now - $(stat -c %Y "$W/ALIVE" 2>/dev/null || echo "$now") ))
  why=""
  (( age > NOCONTACT )) && why="no contact from the PC for ${age} s"
  (( now - LAUNCH_EPOCH > MAX_SEC )) && why="instance older than ${MAX_SEC} s"
  [[ -z "$why" ]] && continue
  echo "$(date '+%F %T') $why: terminating ${INSTANCE_ID:-?}"
  [[ -f "$HOME/.lambda_env" && -n "${INSTANCE_ID:-}" ]] || { echo "no API key or INSTANCE_ID: CANNOT TERMINATE"; exit 1; }
  # shellcheck disable=SC1091
  source "$HOME/.lambda_env"
  for i in $(seq 1 20); do
    for api in $APIS; do
      r=$(curl -s -m 30 -u "$K:" "$api/instance-operations/terminate" \
           -H "Content-Type: application/json" -d "{\"instance_ids\":[\"$INSTANCE_ID\"]}")
      echo "terminate response: $r"
      [[ "$r" == *terminated_instances* ]] && exit 0
    done
    sleep "$EVERY"
  done
done
