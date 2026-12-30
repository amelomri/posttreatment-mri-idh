#!/usr/bin/env bash
# WATCH + COPY TO THE MAC (run on the Mac at any time; Ctrl-C stops only the watching, never the run).
# Every 5 min: status. Every 30 min, and when the main instance has ended (END): copies the run's folders from
# amel-filesystem (through any active instance of the run) to ~/paper2_final_results/L2/<run>/ and verifies the
# checksums; after the final copy of a finished run (PHASE_A/DONE verified) it writes FETCHED: the main instance then
# terminates itself. If no instance of the run is active, it stops and says so (the results stay on amel-filesystem).
#   bash ~/paper2_radiogenomics/lambda_final/mac/watch_final.sh
set -uo pipefail
source "$(dirname "$0")/../config.sh"
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }
M=$(session_file main); [[ -f "$M" ]] || { echo "no main session: nothing launched"; exit 0; }
RUN_ID=$(grep '^RUN_ID=' "$M" | cut -d= -f2)
D="$MAC_RESULTS/$RUN_ID"; mkdir -p "$D"
B="~/$REMOTE_B"
copy() {   # copy <ip>: shared folder (PHASE_A, jobs, masks, conditions, claims) and every worker's run folder
  local ok=1
  rsync -a --partial -e "ssh $SSH_OPTS" "ubuntu@$1:$B/shared_$RUN_ID/" "$D/shared/" || ok=0
  rsync -a --partial -e "ssh $SSH_OPTS" --include "${RUN_ID}_*/***" --exclude '*' "ubuntu@$1:$B/runs/" "$D/runs/" || ok=0
  [[ $ok == 1 ]]
}
verify() {   # PHASE_A sums, every job folder's sums, every run folder's sums
  local bad=0 d
  if [[ -f "$D/shared/PHASE_A/DONE" ]]; then ( cd "$D/shared/PHASE_A" && shasum -a 256 -c --quiet SHA256SUMS ) || bad=1; else bad=2; fi
  for d in "$D"/shared/jobs/*/; do [[ -f "$d/SHA256SUMS" ]] && { ( cd "$d" && shasum -a 256 -c --quiet SHA256SUMS ) || bad=1; }; done
  for d in "$D"/runs/*/; do [[ -f "$d/SHA256SUMS" ]] && { ( cd "$d" && shasum -a 256 -c --quiet SHA256SUMS ) || bad=1; }; done
  return $bad
}
last_copy=0; fetched=0
while true; do
  bash "$KIT_LOCAL/mac/status_final.sh" 2>/dev/null | sed 's/^/  /' | head -20
  IP=""
  for w in "${WORKERS[@]}"; do
    f=$(session_file "$w"); [[ -f "$f" ]] && grep -q "^RUN_ID=$RUN_ID$" "$f" || continue
    read -r st ip _ _ < <(api instance "$(grep '^INSTANCE_ID=' "$f" | cut -d= -f2)")
    [[ "$st" == active ]] && { IP=$ip; break; }
  done
  [[ -n "$IP" ]] || { say "no active instance of run $RUN_ID. Mac copy: $D ($( [[ $fetched == 1 ]] && echo complete || echo 'may be incomplete: the results are on amel-filesystem'))"; break; }
  END=$(ssh $SSH_OPTS "ubuntu@$IP" "test -f $B/runs/${RUN_ID}_main/END && test -f $B/shared_$RUN_ID/PHASE_A/DONE && echo yes" 2>/dev/null)
  if [[ "$END" == yes && $fetched == 0 ]] || (( $(date +%s) - last_copy > 1800 )); then
    say "copying to $D"
    if copy "$IP"; then
      last_copy=$(date +%s)
      verify; v=$?
      if [[ "$END" == yes && $v == 0 && $fetched == 0 ]]; then
        ssh $SSH_OPTS "ubuntu@$IP" "touch $B/runs/${RUN_ID}_main/FETCHED" && fetched=1
        say "final copy verified (PHASE_A, every job and run folder); FETCHED written: the main instance terminates itself"
        say "next, on the Mac: $PY_G0 -I $KIT_LOCAL/mac/a4_record.py --run $RUN_ID   (hashes + QC list -> DECISIONS_LOG.md)"
      elif [[ $v == 1 ]]; then say "checksum differences (files still being written?): copied again next time"; fi
    else
      say "copy failed; retried next time"
    fi
  fi
  sleep 300
done
