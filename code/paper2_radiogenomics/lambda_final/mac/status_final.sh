#!/usr/bin/env bash
# STATUS of the L2 run (read-only): every instance (state, hours, cost), A0 of every worker, claims per job kind
# (done / running / free), the last runner lines of each active instance, PHASE_A.
#   bash ~/paper2_radiogenomics/lambda_final/mac/status_final.sh
set -uo pipefail
source "$(dirname "$0")/../config.sh"
api() { "$PY_MAC" "$API_PY" "$@"; }
M=$(session_file main); [[ -f "$M" ]] || { echo "no main session: nothing launched"; exit 0; }
RUN_ID=$(grep '^RUN_ID=' "$M" | cut -d= -f2)
echo "run $RUN_ID"
IPS=()
for w in "${WORKERS[@]}"; do
  f=$(session_file "$w"); [[ -f "$f" ]] && grep -q "^RUN_ID=$RUN_ID$" "$f" || { echo "  $w: not launched"; continue; }
  # shellcheck disable=SC1090
  ( source "$f"; read -r st ip _ _ < <(api instance "$INSTANCE_ID")
    H=$(python3 -c "import time; print(round((time.time() - $LAUNCH_EPOCH) / 3600, 2))")
    echo "  $w: $INSTANCE_ID $st ($H h since launch, about \$$(python3 -c "print(round($H * $PRICE, 2))"))" )
  st=$(api instance "$(grep '^INSTANCE_ID=' "$f" | cut -d= -f2)" | awk '{print $1" "$2}')
  [[ "$st" == active* ]] && IPS+=("$w:${st#active }")
done
[[ ${#IPS[@]} -gt 0 ]] || { echo "no active instance (results on amel-filesystem; fetch with watch_final.sh --fetch-only)"; exit 0; }
IP=${IPS[0]#*:}
ssh $SSH_OPTS "ubuntu@$IP" "B=~/$REMOTE_B; S=\$B/shared_$RUN_ID; cd \$S/claims 2>/dev/null || { echo '  no claims folder yet (A0 running)'; exit 0; }
  for r in \$B/runs/${RUN_ID}_*; do printf '  A0 %s: ' \"\${r##*_}\"; if [[ -f \$r/A0/a0_result.json ]]; then grep -q '\"passed\": true' \$r/A0/a0_result.json && echo PASSED || echo FAILED; else echo running; fi; done
  [[ -f STOP ]] && echo \"  STOP: \$(cat STOP)\"
  for k in mask cond infer rad gather; do d=0; r=0; for j in \${k}*; do [[ -d \$j ]] || continue; if [[ -f \$j/DONE ]]; then d=\$((d+1)); elif [[ -f \$j/FAILED ]]; then echo \"  FAILED \$j: \$(cat \$j/FAILED)\"; else r=\$((r+1)); fi; done; echo \"  \$k: \$d done, \$r running\"; done
  [[ -f \$S/PHASE_A/DONE ]] && echo \"  PHASE_A written \$(cat \$S/PHASE_A/DONE)\"; true" 2>/dev/null || echo "  (no answer over SSH)"
for x in "${IPS[@]}"; do
  echo "--- ${x%%:*}"; ssh $SSH_OPTS "ubuntu@${x#*:}" "tail -3 ~/fin/logs/runner.log 2>/dev/null || tail -3 ~/fin/logs/run.log" 2>/dev/null
done
