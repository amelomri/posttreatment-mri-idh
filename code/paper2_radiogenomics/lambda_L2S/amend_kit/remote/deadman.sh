#!/usr/bin/env bash
# Dead-man timer (independent of the scheduler): at <deadline epoch> (= the time / cost limit + 15 min) it stops the
# run and terminates the instance, whatever state the run is in (the scheduler normally stops 25 min BEFORE the limit
# and run.sh terminates; this is the safety net if they hang).
#   bash deadman.sh <deadline_epoch> <run pid file> <termination log>
DEADLINE="${1:?}"; PIDF="${2:?}"; TLOG="${3:?}"
while [ "$(date +%s)" -lt "$DEADLINE" ]; do sleep 60; done
echo "$(date '+%F %T') dead-man timer reached (limit + 15 min): stopping and terminating" >> "$TLOG"
[ -f "$PIDF" ] && pkill -TERM -P "$(cat "$PIDF")" 2>/dev/null
if [ "${G12_DRY_TERMINATE:-}" = 1 ]; then echo "DRY RUN: would terminate ${INSTANCE_ID:-?}" >> "$TLOG"; exit 0; fi
# shellcheck disable=SC1091
source "$HOME/.lambda_env" 2>/dev/null
for i in 1 2 3 4 5; do
  r=$(curl -s -m 30 -u "${K:-}:" https://cloud.lambdalabs.com/api/v1/instance-operations/terminate \
       -H "Content-Type: application/json" -d "{\"instance_ids\":[\"${INSTANCE_ID:-}\"]}")
  echo "$(date '+%F %T') terminate response: $r" >> "$TLOG"
  case "$r" in *terminated_instances*) exit 0 ;; esac
  sleep 30
done
