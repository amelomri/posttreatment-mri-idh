#!/usr/bin/env bash
# RESULTS OF ALL INSTANCES ON THE MAC, MERGED (you run this; e.g. at 06:00):
#   1. copies from amel-filesystem (no checkpoints): the main run's folder, every helper's folder, the helpers' merged
#      reports and the claims, through any instance that is still running; if none is running, a small instance is
#      started ONLY to read the filesystem, after you type yes, and terminated right after the copy;
#   2. verifies the checksums of every copied run folder;
#   3. writes the merged reports on the Mac from all folders (g12/merge.py: the same code as on the instances):
#      ~/paper2_gate12_results/MERGED/REPORT_GATE1.md, REPORT_GATE2.md, REPORT_STAGE4.md, SOURCES.md;
#   4. writes the pre-registered addendum (mac/addendum_gate12.py): ~/paper2_gate12_results/MERGED/REPORT_ADDENDUM.md.
#   bash ~/paper2_radiogenomics/lambda_gate12/mac/results_gate12.sh
set -uo pipefail
source "$(dirname "$0")/../config.sh"
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }
MAIN_RUN=$(grep '^RUN_ID=' "$MAC_RESULTS/.session" | cut -d= -f2)
DM="$MAC_RESULTS/$MAIN_RUN/run"; DH="$MAC_RESULTS/helpers"; M="$MAC_RESULTS/MERGED"
mkdir -p "$DM" "$DH/runs" "$DH/merged_lambda" "$DH/claims"
copy() {   # copy <ip>
  local E="-e \"ssh $SSH_OPTS\" --exclude '*.pt' --exclude nnunet_inputs --exclude '*.part'"
  for i in 1 2 3; do eval rsync -a --partial $E "ubuntu@$1:~/$MAIN_BASE/runs/$MAIN_RUN/" "$DM/" && break; sleep 20; done
  for i in 1 2 3; do eval rsync -a --partial $E "ubuntu@$1:~/$HELPER_BASE/runs/" "$DH/runs/" && break; sleep 20; done
  eval rsync -a --partial $E "ubuntu@$1:~/$HELPER_BASE/merged/" "$DH/merged_lambda/" 2>/dev/null
  eval rsync -a --partial $E "ubuntu@$1:~/$HELPER_BASE/claims/" "$DH/claims/" 2>/dev/null
  for d in "$DM" "$DH"/runs/*; do
    [[ -f "$d/SHA256SUMS" ]] || { say "  $(basename "$d"): no SHA256SUMS yet"; continue; }
    grep -v '\.pt$' "$d/SHA256SUMS" > "$d/.sums_nockpt"
    if ( cd "$d" && shasum -a 256 -c --quiet .sums_nockpt 2>/dev/null ); then say "  $(basename "$d"): checksums verified ($(wc -l < "$d/.sums_nockpt" | tr -d ' ') files)"
    else say "  $(basename "$d"): checksum differences (files still being written while the run is active; fine to re-run later)"; fi
  done
}
IP=""
for S in "$MAC_RESULTS/.session" "$MAC_RESULTS"/.session_w*; do
  [[ -f "$S" ]] || continue
  iid=$(grep '^INSTANCE_ID=' "$S" | cut -d= -f2)
  read -r st ip _ _ < <(api instance "$iid")
  [[ "$st" == active ]] && { IP=$ip; say "copying through the running instance $iid"; break; }
done
if [[ -n "$IP" ]]; then
  copy "$IP"
else
  echo "No instance is running. To read amel-filesystem a small instance must be started (billing starts), used only"
  echo "for the copy, and terminated right after."
  read -r T P < <(api cheapest)
  [[ "$T" != none ]] || { echo "no instance type with capacity in us-east-1 right now; try later"; exit 1; }
  read -r -p "Launch $T (\$$P/h) to copy the results? Type yes: " ok
  [[ "$ok" == yes ]] || { echo "cancelled (the merged reports below use what is already on the Mac)"; }
  if [[ "$ok" == yes ]]; then
    T0=$(date +%s)
    IID=$(api launch "$T" "paper2-gate12-fetch"); [[ "$IID" != FAILED* && -n "$IID" ]] || { echo "launch failed: $IID"; exit 1; }
    fin() { say "terminating the fetch instance $IID"; api terminate "$IID"
            say "fetch instance time $(( ($(date +%s) - T0) / 60 )) min, about \$$(python3 -c "print(round(($(date +%s) - $T0) / 3600 * $P, 2))")"; }
    trap fin EXIT
    for i in $(seq 1 60); do read -r s ip _ _ < <(api instance "$IID"); [[ "$s" == active && "$ip" != - ]] && { IP=$ip; break; }; sleep 15; done
    [[ -n "$IP" ]] || { say "fetch instance not active after 15 min"; exit 1; }
    for i in $(seq 1 30); do ssh $SSH_OPTS "ubuntu@$IP" true 2>/dev/null && break; sleep 10; done
    copy "$IP"
  fi
fi

say "merged reports on the Mac (same code as on the instances) -> $M"
ROOTS=("$DM"); for d in "$DH"/runs/*; do [[ -d "$d/jobs" ]] && ROOTS+=("$d"); done
export G12_INPUTS="$BUNDLE/inputs" G12_KIT="$KIT_LOCAL" G12_PROJECT="$PROJECT_LOCAL" PYTHONPATH="$KIT_LOCAL"
"$PY_MAC" -m g12.merge --out "$M" --what all --roots "${ROOTS[@]}" > "$MAC_RESULTS/merge_mac.log" 2>&1 \
  && say "merged Gate 1 / Gate 2 reports written" || say "merge finished with errors (see $MAC_RESULTS/merge_mac.log)"
"$PY_MAC" "$KIT_LOCAL/mac/addendum_gate12.py" --run "$M" >> "$MAC_RESULTS/merge_mac.log" 2>&1 \
  && say "addendum report written" || say "addendum finished with errors (see $MAC_RESULTS/merge_mac.log)"
echo
grep -h -E "^\*\*(Stage 4 check|Gate 1 decision|Gate 2 decisions)" "$M"/REPORT_STAGE4.md "$M"/REPORT_GATE1.md "$M"/REPORT_GATE2.md 2>/dev/null | cut -c1-220
grep -h -E "finished runs from" "$M/SOURCES.md" 2>/dev/null | cut -c1-220
ls -1 "$M" | grep -E "REPORT|SOURCES" | sed "s|^|   $M/|"
