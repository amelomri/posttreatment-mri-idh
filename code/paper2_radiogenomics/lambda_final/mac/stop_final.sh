#!/usr/bin/env bash
# EMERGENCY STOP of the L2 run.
#   bash stop_final.sh all        (default) claims/STOP: every instance stops its jobs, copies its logs with
#                                 checksums and terminates itself; after 20 min, any instance still up is terminated
#                                 through the API
#   bash stop_final.sh w1|w2|main only that instance (its STOP file: the guard stops it, copies, terminates); its
#                                 claims become stale after 75 min and are taken over by the other instances
set -uo pipefail
source "$(dirname "$0")/../config.sh"
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }
WHAT="${1:-all}"
M=$(session_file main); [[ -f "$M" ]] || { echo "no main session: nothing to stop"; exit 0; }
RUN_ID=$(grep '^RUN_ID=' "$M" | cut -d= -f2)
declare -a TARGETS=()
for w in "${WORKERS[@]}"; do
  [[ "$WHAT" == all || "$WHAT" == "$w" ]] || continue
  f=$(session_file "$w"); [[ -f "$f" ]] && grep -q "^RUN_ID=$RUN_ID$" "$f" || continue
  TARGETS+=("$w:$(grep '^INSTANCE_ID=' "$f" | cut -d= -f2)")
done
[[ ${#TARGETS[@]} -gt 0 ]] || { echo "no instance of run $RUN_ID matches '$WHAT'"; exit 0; }
read -r -p "Stop $WHAT of run $RUN_ID (${TARGETS[*]})? Type yes: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }
B="~/$REMOTE_B"
sent=0
for t in "${TARGETS[@]}"; do
  read -r st ip _ _ < <(api instance "${t#*:}")
  [[ "$st" == active ]] || { say "${t%%:*}: $st"; continue; }
  if [[ "$WHAT" == all ]]; then
    ssh $SSH_OPTS "ubuntu@$ip" "echo \"\$(date '+%F %T') STOP requested from the Mac\" > $B/shared_$RUN_ID/claims/STOP" 2>/dev/null && { sent=1; say "claims/STOP written: every instance stops"; break; }
  else
    ssh $SSH_OPTS "ubuntu@$ip" "touch $B/runs/${RUN_ID}_${t%%:*}/STOP ~/fin/STOP" 2>/dev/null && { sent=1; say "${t%%:*}: STOP written"; }
  fi
done
[[ $sent == 1 ]] || say "no instance reachable over SSH: terminating through the API"
for i in $(seq 1 40); do
  left=0
  for t in "${TARGETS[@]}"; do read -r st _ _ _ < <(api instance "${t#*:}"); [[ "$st" == active || "$st" == booting ]] && left=1; done
  [[ $left == 0 ]] && { say "terminated by themselves (logs copied to amel-filesystem)"; exit 0; }
  [[ $sent == 0 ]] && break
  sleep 30
done
for t in "${TARGETS[@]}"; do
  read -r st _ _ _ < <(api instance "${t#*:}")
  [[ "$st" == active || "$st" == booting ]] && { say "terminating ${t%%:*} (${t#*:}) through the API"; api terminate "${t#*:}"; }
done
